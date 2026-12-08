"""The only module that talks to OpenAI. Every call has a timeout and a clear failure, so the pipeline can fall
back to rules or local models instead of stopping. Extraction answers are cached on disk; their input is masked
text. Voice transcripts and photo text are never cached, because they are not masked yet when they come back."""
from __future__ import annotations

import base64
import hashlib
import json
import logging

from .config import Settings
from .prompts import ASR_HINT, ASR_SYSTEM, CRITIC_SYSTEM, HANDWRITING_SYSTEM, build_extraction_messages
from .schemas import Critique, Extraction, ExtractionLLM

log = logging.getLogger('arzi.llm')


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(self, settings: Settings, client=None):
        self.s = settings
        self.client = client
        if self.client is None and settings.llm_enabled:
            from openai import OpenAI
            # Gemini is reached through its OpenAI-compatible endpoint; its free tier answers 429 when busy, so retry more
            kw = {'api_key': settings.ai_api_key, 'timeout': settings.llm_timeout_s,
                  'max_retries': 3 if settings.ai_provider == 'gemini' else 1}
            if settings.openai_base_url:
                kw['base_url'] = settings.openai_base_url
            self.client = OpenAI(**kw)
        self.cache_dir = settings.cache_dir / 'llm'
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.stats = {'calls': 0, 'cache_hits': 0, 'errors': 0, 'input_tokens': 0, 'output_tokens': 0, 'last_error': None}
        self._last_call = 0.0
        self.purged = self._purge_raw_transcripts()

    def _purge_raw_transcripts(self) -> int:
        """Before v0.5 voice transcripts and photo text were cached here BEFORE masking, so phone or Aadhaar
        numbers a citizen spoke or wrote sat on disk. Only masked text may reach the cache: delete those files."""
        n = 0
        for f in self.cache_dir.glob('*.json'):
            try:
                v = json.loads(f.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if isinstance(v, dict) and 'text' in v and 'issues' not in v:
                f.unlink(missing_ok=True)
                n += 1
        if n:
            log.warning('deleted %d cached raw transcripts (made before v0.5)', n)
        return n

    @property
    def available(self) -> bool:
        return self.client is not None

    # ---------------------------------------------------------------- cache
    def _pace(self) -> None:
        """Space AI calls out (ARZI_LLM_MIN_INTERVAL_S), so a free tier's per-minute limit is not hit."""
        import time
        wait = self.s.llm_min_interval_s - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        self._last_call = time.monotonic()

    def _key(self, *parts) -> str:
        return hashlib.sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True).encode()).hexdigest()

    def _get(self, key):
        p = self.cache_dir / f'{key}.json'
        if p.exists():
            self.stats['cache_hits'] += 1
            return json.loads(p.read_text(encoding='utf-8'))
        return None

    def _put(self, key, value) -> None:
        (self.cache_dir / f'{key}.json').write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')

    def _usage(self, resp) -> None:
        u = getattr(resp, 'usage', None)
        if u:
            self.stats['input_tokens'] += getattr(u, 'prompt_tokens', 0) or 0
            self.stats['output_tokens'] += getattr(u, 'completion_tokens', 0) or 0

    # ---------------------------------------------------------------- extraction
    def extract(self, text: str, catalogue: str, examples: list[dict]) -> Extraction:
        if not self.available:
            raise LLMError('LLM not configured')
        messages = build_extraction_messages(text, catalogue, examples)   # text is already masked
        key = self._key('extract', self.s.llm_model, messages)
        cached = self._get(key)
        if cached:
            return Extraction.model_validate(cached)
        kw = {'temperature': self.s.llm_temperature} if self.s.llm_temperature is not None else {}
        last_err = None
        for attempt in range(2):
            self.stats['calls'] += 1
            try:
                self._pace()
                resp = self.client.chat.completions.parse(model=self.s.llm_model, messages=messages,
                                                          response_format=ExtractionLLM, **kw)
                self._usage(resp)
                msg = resp.choices[0].message
                if getattr(msg, 'refusal', None):
                    raise LLMError(f'model refused: {msg.refusal}')
                if msg.parsed is None:
                    raise LLMError('no structured output returned')
                self._put(key, msg.parsed.model_dump())
                return msg.parsed
            except Exception as e:   # noqa: BLE001
                self.stats['errors'] += 1
                last_err = e
                name = type(e).__name__
                self.stats['last_error'] = f'{name}: {str(e)[:200]}'
                if name in ('APIConnectionError', 'APITimeoutError', 'RateLimitError', 'AuthenticationError',
                            'PermissionDeniedError', 'NotFoundError', 'BadRequestError'):
                    break     # no point repairing: fall back to rules now
                messages = messages + [{'role': 'user', 'content': f'Your previous answer could not be used ({name}). '
                                        'Return the JSON again, following the schema exactly.'}]
        raise LLMError(f'extraction failed: {type(last_err).__name__}: {last_err}')

    # ---------------------------------------------------------------- handwriting
    def critique(self, text: str, reading_a: str, reading_b: str) -> dict:
        """The AI critic (see critic.py): one structured call, cached, only when the two readers disagree."""
        key = self._key('critic-v1', self.s.llm_model, text, reading_a, reading_b)
        cached = self._get(key)
        if cached:
            return cached
        if not self.available:
            raise LLMError('LLM not configured')
        self.stats['calls'] += 1
        self.stats['critic_calls'] = self.stats.get('critic_calls', 0) + 1
        try:
            self._pace()
            resp = self.client.chat.completions.parse(model=self.s.llm_model, response_format=Critique, messages=[
                {'role': 'system', 'content': CRITIC_SYSTEM},
                {'role': 'user', 'content': f'Complaint (personal details hidden):\n"""{text}"""\n\n'
                                            f'Reading A (AI reader):\n{reading_a}\n\nReading B (keyword rules):\n{reading_b}'}])
            self._usage(resp)
            parsed = resp.choices[0].message.parsed
            if parsed is None:
                raise LLMError('no structured output returned')
        except Exception as e:   # noqa: BLE001
            self.stats['errors'] += 1
            self.stats['last_error'] = f'{type(e).__name__}: {str(e)[:200]}'
            raise LLMError(f'critic failed: {type(e).__name__}') from e
        out = parsed.model_dump()
        self._put(key, out)
        return out

    def read_handwriting(self, image: bytes, mime: str = 'image/jpeg') -> str:
        """Photo -> text. Never cached: the text is not masked yet (masking runs on it next, in the pipeline)."""
        if not self.available:
            raise LLMError('LLM not configured')
        url = f'data:{mime};base64,{base64.b64encode(image).decode()}'
        self.stats['calls'] += 1
        try:
            self._pace()
            resp = self.client.chat.completions.create(model=self.s.vision_model, messages=[
                {'role': 'system', 'content': HANDWRITING_SYSTEM},
                {'role': 'user', 'content': [{'type': 'text', 'text': 'Transcribe this letter.'},
                                             {'type': 'image_url', 'image_url': {'url': url}}]}])
        except Exception as e:   # noqa: BLE001
            self.stats['errors'] += 1
            raise LLMError(f'handwriting reading failed: {type(e).__name__}: {e}') from e
        self._usage(resp)
        return (resp.choices[0].message.content or '').strip()

    # ---------------------------------------------------------------- speech
    def _gemini_transcribe(self, audio: bytes, filename: str) -> str:
        """Gemini has no separate transcription model: the chat model listens to the audio and writes what was said.
        The OpenAI-compatible endpoint takes WAV, so the note is converted first (one piece; Gemini takes long audio)."""
        from .audio import to_wav
        wav = to_wav(audio, filename)[0]
        self._pace()
        resp = self.client.chat.completions.create(model=self.s.asr_model, messages=[
            {'role': 'system', 'content': ASR_SYSTEM},
            {'role': 'user', 'content': [
                {'type': 'text', 'text': 'Transcribe this voice note. Words that may occur: ' + ASR_HINT},
                {'type': 'input_audio', 'input_audio': {'data': base64.b64encode(wav).decode(), 'format': 'wav'}}]}])
        self._usage(resp)
        return (resp.choices[0].message.content or '').strip()

    def transcribe(self, audio: bytes, filename: str = 'note.webm', language: str | None = 'hi') -> str:
        """Voice -> text. Never cached, for the same reason as photos: the transcript is not masked yet."""
        errors = []
        if self.s.gnani_api_key:      # Gnani Prisma: built for Indian languages and code-mixed speech
            self.stats['calls'] += 1
            try:
                from .audio import gnani_transcribe
                text = gnani_transcribe(audio, filename, self.s)
                if text:
                    return text
                errors.append('gnani: empty transcript')
            except Exception as e:   # noqa: BLE001
                self.stats['errors'] += 1
                errors.append(f'gnani: {e}')
        if self.available and self.s.ai_provider == 'gemini':
            self.stats['calls'] += 1
            try:
                return self._gemini_transcribe(audio, filename)
            except Exception as e:   # noqa: BLE001
                self.stats['errors'] += 1
                errors.append(f'{self.s.asr_model}: {type(e).__name__}: {str(e)[:120]}')
        elif self.available:
            for model in (self.s.asr_model, self.s.asr_fallback_model):
                if not model:
                    continue
                self.stats['calls'] += 1
                try:
                    kw = {'language': language} if language else {}
                    r = self.client.audio.transcriptions.create(model=model, file=(filename, audio), prompt=ASR_HINT, **kw)
                    return (getattr(r, 'text', None) or str(r)).strip()
                except Exception as e:   # noqa: BLE001
                    self.stats['errors'] += 1
                    errors.append(f'{model}: {type(e).__name__}')
        try:   # local fallback, if the team installed faster-whisper
            import tempfile

            from faster_whisper import WhisperModel
            with tempfile.NamedTemporaryFile(suffix='.' + filename.rsplit('.', 1)[-1]) as f:
                f.write(audio)
                f.flush()
                segs, _ = WhisperModel('small', compute_type='int8').transcribe(f.name, language=language)
                return ' '.join(s.text.strip() for s in segs).strip()
        except ImportError:
            errors.append('local: faster-whisper not installed')
        except Exception as e:   # noqa: BLE001
            errors.append(f'local: {type(e).__name__}')
        reason = '; '.join(errors) or 'no speech service is configured (set GNANI_API_KEY or GEMINI_API_KEY)'
        self.stats['last_speech_error'] = reason
        log.warning('speech-to-text failed: %s', reason)      # shows in the server's terminal, unlike the 503 body
        raise LLMError('speech-to-text failed: ' + reason)

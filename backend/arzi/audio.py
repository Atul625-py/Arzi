"""Voice notes in the form each speech service accepts (v0.5).

The citizen app records WebM/Opus (Chrome), MP4 (Safari) or OGG (Firefox), up to 120 seconds, and converts it to
16 kHz mono WAV in the browser before sending. Gnani Prisma takes WAV, MP3, OGG, FLAC, AAC or M4A of at most 30 seconds
per request; Gemini's OpenAI-compatible chat endpoint takes WAV. So a WAV note is cut into pieces of at most 29
seconds with Python's own wave module (no ffmpeg needed); anything else is converted with ffmpeg when it is installed.
Nothing is written outside a temporary folder that is deleted at once: the audio is not masked yet."""
from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
import time
import wave
from pathlib import Path


class AudioError(RuntimeError):
    pass


def has_ffmpeg() -> bool:
    return shutil.which('ffmpeg') is not None


def wav_info(audio: bytes) -> tuple[int, int, int, int] | None:
    """(channels, bytes per sample, sample rate, frames) for a PCM WAV file, else None."""
    if audio[:4] != b'RIFF' or audio[8:12] != b'WAVE':
        return None
    try:
        with wave.open(io.BytesIO(audio)) as w:
            return w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
    except (wave.Error, EOFError):
        return None


def split_wav(audio: bytes, max_seconds: float | None = None) -> list[bytes]:
    """Cut a PCM WAV into pieces of at most max_seconds, without ffmpeg."""
    parts = []
    with wave.open(io.BytesIO(audio)) as w:
        ch, width, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
        per = int(max_seconds * rate) if max_seconds else w.getnframes()
        while True:
            frames = w.readframes(max(per, 1))
            if not frames:
                break
            out = io.BytesIO()
            with wave.open(out, 'wb') as o:
                o.setnchannels(ch)
                o.setsampwidth(width)
                o.setframerate(rate)
                o.writeframes(frames)
            parts.append(out.getvalue())
    return parts


def to_wav(audio: bytes, filename: str = 'note.webm', max_seconds: float | None = None) -> list[bytes]:
    """Any recording -> 16 kHz mono WAV; with max_seconds, cut into pieces no longer than that."""
    info = wav_info(audio)
    ffmpeg = shutil.which('ffmpeg')
    if info and (info[:3] == (1, 2, 16000) or not ffmpeg):     # already right (the citizen app sends this), or no ffmpeg
        parts = [p for p in split_wav(audio, max_seconds) if len(p) > 44 + int(0.1 * info[2]) * info[0] * info[1]]
        if not parts:
            raise AudioError('the recording has no audio')
        return parts
    if not ffmpeg:
        raise AudioError('this recording is not WAV and ffmpeg is not installed, so it cannot be converted')
    ext = (filename.rsplit('.', 1)[-1] if '.' in filename else 'webm').lower()[:5]
    with tempfile.TemporaryDirectory(prefix='arzi_audio_') as d:
        src = Path(d) / f'in.{ext}'
        src.write_bytes(audio)
        cmd = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-i', str(src), '-ac', '1', '-ar', '16000']
        if max_seconds:
            cmd += ['-f', 'segment', '-segment_time', str(max_seconds), '-reset_timestamps', '1', str(Path(d) / 'out%03d.wav')]
        else:
            cmd += [str(Path(d) / 'out000.wav')]
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=60)
        except subprocess.CalledProcessError as e:
            raise AudioError(f'ffmpeg could not read the recording: {e.stderr.decode(errors="replace")[:200]}') from e
        except subprocess.TimeoutExpired as e:
            raise AudioError('ffmpeg took too long') from e
        parts = [p.read_bytes() for p in sorted(Path(d).glob('out*.wav'))]
    parts = [p for p in parts if len(p) > 44 + 3200]     # drop empty or under-0.1-second tails
    if not parts:
        raise AudioError('the recording has no audio')
    return parts


def gnani_transcribe(audio: bytes, filename: str, settings) -> str:
    """Gnani Prisma REST (POST https://api.vachana.ai/stt/v3, header X-API-Key-ID, form audio_file, model,
    language_code, format). One request at a time, each at most 30 seconds; the pieces are joined in order."""
    import httpx
    pieces = to_wav(audio, filename, max_seconds=29)
    texts = []
    for i, wav in enumerate(pieces):
        for attempt in range(2):          # Gnani allows one active request at a time: wait once on 429
            try:
                r = httpx.post(settings.gnani_url, headers={'X-API-Key-ID': settings.gnani_api_key},
                               data={'model': settings.gnani_model, 'language_code': settings.gnani_language,
                                     'format': settings.gnani_format},
                               files={'audio_file': (f'note-{i + 1}.wav', wav, 'audio/wav')}, timeout=settings.llm_timeout_s)
            except httpx.HTTPError as e:
                raise AudioError(f'Gnani unreachable: {type(e).__name__}') from e
            if r.status_code != 429:
                break
            time.sleep(1.0)
        if r.status_code != 200:
            try:
                code = (r.json().get('error') or {}).get('code') or r.json().get('code') or r.json().get('message')
            except ValueError:
                code = r.text[:80]
            raise AudioError(f'Gnani answered {r.status_code} ({code})')
        body = r.json()
        texts.append((body.get('transcript') or body.get('text') or '').strip())
    return ' '.join(t for t in texts if t).strip()

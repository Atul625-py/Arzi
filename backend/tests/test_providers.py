"""Gemini and Gnani as AI providers (v0.5, built at the hackathon on 8 Dec 2026).

Gemini is reached through its OpenAI-compatible endpoint, so the tested OpenAI path serves both; Gemini has no
separate transcription model, so a voice note goes to the chat model as WAV audio. Gnani Prisma (built for Indian
languages) is tried first for voice when its key is set: at most 30 seconds per request, one request at a time, WAV.
No test here touches the network: the services are stand-ins. The first live run is on a laptop with real keys."""
import io
import wave
from types import SimpleNamespace

import pytest

import arzi.audio as AU
from arzi.config import GEMINI_OPENAI_URL, Settings
from arzi.llm import LLMClient
from eval.tune_thresholds import choose_gate, choose_merge

ENV = ['ARZI_LLM_MODEL', 'ARZI_VISION_MODEL', 'ARZI_ASR_MODEL', 'ARZI_ASR_FALLBACK_MODEL', 'ARZI_EMBED_MODEL',
       'OPENAI_BASE_URL', 'OPENAI_API_KEY', 'GNANI_API_KEY', 'ARZI_MERGE_GEMINI']


def gemini_settings(monkeypatch, tmp_path, gnani=False) -> Settings:
    for k in ENV:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv('ARZI_AI_PROVIDER', 'gemini')
    monkeypatch.setenv('GEMINI_API_KEY', 'test-gemini-key')
    if gnani:
        monkeypatch.setenv('GNANI_API_KEY', 'test-gnani-key')
    s = Settings()
    s.cache_dir = tmp_path / 'cache'
    return s


def wav_seconds(seconds: float, rate: int = 16000) -> bytes:
    out = io.BytesIO()
    with wave.open(out, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b'\x01\x00' * int(seconds * rate))
    return out.getvalue()


def seconds_of(wav: bytes) -> float:
    with wave.open(io.BytesIO(wav)) as w:
        return w.getnframes() / w.getframerate()


def test_gemini_settings_point_every_model_at_gemini(monkeypatch, tmp_path):
    s = gemini_settings(monkeypatch, tmp_path)
    assert s.openai_base_url == GEMINI_OPENAI_URL and s.ai_api_key == 'test-gemini-key' and s.llm_enabled
    assert s.llm_model == s.vision_model == s.asr_model == 'gemini-3.5-flash-lite'
    assert s.embed_model == 'gemini-embedding-001' and s.asr_fallback_model is None
    assert s.speech_services == ['Google Gemini'] and s.outside_ai_services == ['Google Gemini']
    assert not s.thresholds_tuned('gemini') and s.thresholds_tuned('hash')     # provisional until tuned


def test_gnani_comes_first_for_voice_and_is_named_for_citizens(monkeypatch, tmp_path):
    s = gemini_settings(monkeypatch, tmp_path, gnani=True)
    assert s.speech_services == ['Gnani Prisma', 'Google Gemini']
    assert s.outside_ai_services == ['Gnani Prisma', 'Google Gemini']


def test_a_wav_note_is_cut_into_pieces_without_ffmpeg(monkeypatch):
    monkeypatch.setattr(AU.shutil, 'which', lambda _name: None)
    parts = AU.to_wav(wav_seconds(70), 'voice-note.wav', max_seconds=29)
    assert [round(seconds_of(p)) for p in parts] == [29, 29, 12]
    with pytest.raises(AU.AudioError):
        AU.to_wav(b'\x1aE\xdf\xa3 not a wav', 'voice-note.webm')       # WebM needs ffmpeg, and there is none


def test_gnani_gets_each_piece_in_order_and_waits_once_when_busy(monkeypatch, tmp_path):
    s = gemini_settings(monkeypatch, tmp_path, gnani=True)
    calls, busy = [], {'left': 1}

    def post(url, headers, data, files, timeout):
        if busy['left']:
            busy['left'] -= 1
            return SimpleNamespace(status_code=429, json=lambda: {'success': False}, text='busy')
        calls.append((url, headers, data, files['audio_file']))
        return SimpleNamespace(status_code=200, json=lambda: {'success': True, 'transcript': f'part {len(calls)}'})

    import httpx
    monkeypatch.setattr(httpx, 'post', post)
    monkeypatch.setattr(AU.time, 'sleep', lambda _s: None)
    assert AU.gnani_transcribe(wav_seconds(65), 'voice-note.wav', s) == 'part 1 part 2 part 3'
    url, headers, data, (name, wav, mime) = calls[0]
    assert url == 'https://api.vachana.ai/stt/v3' and headers == {'X-API-Key-ID': 'test-gnani-key'}
    assert data == {'model': 'prisma-v3.0', 'language_code': 'hi-IN,en-IN', 'format': 'codemix'}
    assert mime == 'audio/wav' and seconds_of(wav) <= 29.0


class FakeGemini:
    """Stands in for the OpenAI client pointed at Gemini: records what was sent, answers with a transcript."""

    def __init__(self):
        self.sent = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, model, messages, **kw):
        self.sent.append((model, messages))
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(message=SimpleNamespace(content=' गोमती नगर में पानी नहीं आ रहा '))])


def test_voice_goes_to_gnani_first_then_falls_back_to_gemini(monkeypatch, tmp_path):
    s = gemini_settings(monkeypatch, tmp_path, gnani=True)
    fake = FakeGemini()
    llm = LLMClient(s, client=fake)
    monkeypatch.setattr(AU, 'gnani_transcribe', lambda *a: 'Aliganj mein bijli nahi hai')
    assert llm.transcribe(wav_seconds(5), 'voice-note.wav') == 'Aliganj mein bijli nahi hai' and not fake.sent

    def down(*a):
        raise AU.AudioError('Gnani answered 503')
    monkeypatch.setattr(AU, 'gnani_transcribe', down)
    assert llm.transcribe(wav_seconds(5), 'voice-note.wav') == 'गोमती नगर में पानी नहीं आ रहा'
    model, messages = fake.sent[0]
    audio_part = messages[1]['content'][1]
    assert model == 'gemini-3.5-flash-lite' and audio_part['type'] == 'input_audio'
    assert audio_part['input_audio']['format'] == 'wav' and 'Do not translate' in messages[0]['content']


def test_tuning_prefers_precision_for_merging_and_the_lowest_safe_gate():
    merges = {0.6: {'duplicate_precision_pct': 88.0, 'duplicate_recall_pct': 97.0},
              0.7: {'duplicate_precision_pct': 96.0, 'duplicate_recall_pct': 90.0},
              0.8: {'duplicate_precision_pct': 99.0, 'duplicate_recall_pct': 70.0}}
    assert choose_merge(merges) == 0.7          # the best F1 among those that keep precision at 95% or more
    gates = {0.4: {'auto_routed_accuracy_pct': 96.5}, 0.5: {'auto_routed_accuracy_pct': 98.8},
             0.6: {'auto_routed_accuracy_pct': 99.4}}
    assert choose_gate(gates) == 0.5


@pytest.mark.skipif(not AU.has_ffmpeg(), reason='ffmpeg not installed')
def test_a_webm_note_is_converted_with_ffmpeg_when_it_is_installed(tmp_path):
    import subprocess
    src = tmp_path / 'note.webm'
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=65',
                    '-ac', '2', '-ar', '48000', '-c:a', 'libopus', str(src)], check=True)
    parts = AU.to_wav(src.read_bytes(), 'voice-note.webm', max_seconds=29)
    assert [round(seconds_of(p)) for p in parts] == [29, 29, 7]
    assert AU.wav_info(parts[0])[:3] == (1, 2, 16000)          # mono, 16-bit, 16 kHz


def test_openai_model_names_left_in_env_are_not_sent_to_gemini(monkeypatch, tmp_path):
    """The old .env template set OpenAI model names; with Gemini they are replaced, and health says so."""
    for k, v in {'ARZI_LLM_MODEL': 'gpt-4.1-mini', 'ARZI_ASR_MODEL': 'gpt-4o-mini-transcribe',
                 'ARZI_ASR_FALLBACK_MODEL': 'whisper-1', 'ARZI_EMBED_MODEL': 'text-embedding-3-small'}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv('ARZI_AI_PROVIDER', 'gemini')
    monkeypatch.setenv('GEMINI_API_KEY', 'test-gemini-key')
    s = Settings()
    assert s.llm_model == s.vision_model == s.asr_model == 'gemini-3.5-flash-lite'
    assert s.embed_model == 'gemini-embedding-001' and s.asr_fallback_model is None
    assert len(s.warnings) == 4 and all('Remove the line' in w for w in s.warnings)
    monkeypatch.setenv('ARZI_LLM_MODEL', 'gemini-3.6-flash')        # a Gemini model chosen on purpose is kept
    assert Settings().llm_model == 'gemini-3.6-flash'


def test_gemini_embeddings_keep_their_order_when_not_every_vector_is_numbered():
    """Found on the first live run (8 Dec 2026): Gemini's OpenAI-compatible endpoint left index empty on some
    vectors, and sorting by index crashed with "'<' not supported between instances of 'int' and 'NoneType'"."""
    from arzi.embed import OpenAIEmbedder

    def reply(index_of, vectors):
        data = [SimpleNamespace(index=index_of(k), embedding=v) for k, v in enumerate(vectors)]
        return SimpleNamespace(data=data)

    gemini = SimpleNamespace(embeddings=SimpleNamespace(
        create=lambda model, input: reply(lambda k: 0 if k == 0 else None, [[1.0, 0.0], [0.0, 2.0], [3.0, 3.0]][:len(input)])))
    out = OpenAIEmbedder(gemini, 'gemini-embedding-001', 'gemini').embed(['a', 'b', 'c'])
    assert out.shape == (3, 2) and out[0][0] == 1.0 and out[1][1] == 1.0     # order kept, rows normalised
    openai = SimpleNamespace(embeddings=SimpleNamespace(
        create=lambda model, input: SimpleNamespace(data=[SimpleNamespace(index=1, embedding=[0.0, 1.0]),
                                                          SimpleNamespace(index=0, embedding=[1.0, 0.0])])))
    assert OpenAIEmbedder(openai, 'text-embedding-3-small').embed(['x', 'y'])[0][0] == 1.0   # numbered: sorted
    short = SimpleNamespace(embeddings=SimpleNamespace(create=lambda model, input: SimpleNamespace(data=[])))
    with pytest.raises(RuntimeError, match='sent 1 texts, got 0'):
        OpenAIEmbedder(short, 'gemini-embedding-001', 'gemini').embed(['z'])


def test_ai_calls_can_be_spaced_for_a_free_tier_and_tuning_keeps_duplicate_groups_whole(tmp_path):
    import time
    from eval.tune_thresholds import dev_subset
    s = Settings()
    s.llm_min_interval_s = 0.05
    llm = LLMClient(s, client=FakeGemini())
    t = time.monotonic()
    llm._pace()
    llm._pace()
    assert time.monotonic() - t >= 0.05
    import json
    rows = [json.loads(l) for l in open(dev_subset(40), encoding='utf-8')]
    everything = [json.loads(l) for l in open(dev_subset(0), encoding='utf-8')]
    assert 40 <= len(rows) < len(everything)
    for cid in {r['cluster_id'] for r in rows}:                   # a group is either whole or absent
        assert sum(r['cluster_id'] == cid for r in rows) == sum(r['cluster_id'] == cid for r in everything)


def test_why_voice_failed_is_logged_and_kept_for_health(monkeypatch, tmp_path, caplog):
    s = gemini_settings(monkeypatch, tmp_path, gnani=True)
    llm = LLMClient(s, client=FakeGemini())
    monkeypatch.setattr(AU.shutil, 'which', lambda _name: None)          # a laptop without ffmpeg
    from arzi.llm import LLMError
    with pytest.raises(LLMError), caplog.at_level('WARNING'):
        llm.transcribe(b'\x1aE\xdf\xa3 webm bytes', 'voice-note.webm')  # an old citizen build still sends WebM
    reason = llm.stats['last_speech_error']
    assert 'gnani' in reason and 'ffmpeg is not installed' in reason and 'gemini-3.5-flash-lite' in reason
    assert 'speech-to-text failed' in caplog.text

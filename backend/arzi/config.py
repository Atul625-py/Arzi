"""All settings in one place. Model names come from environment variables, so switching to the
models the organisers provide is a one-line change in .env."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_DIR / 'data'


def _load_dotenv() -> None:
    """Minimal .env loader (no extra dependency). Existing environment variables win."""
    for p in (BACKEND_DIR / '.env', BACKEND_DIR.parent / '.env'):
        if p.exists():
            for line in p.read_text(encoding='utf-8').splitlines():
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


def _env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return v if v not in (None, '') else default


def _f(name: str, default: float) -> float:
    return float(_env(name, str(default)))


GEMINI_OPENAI_URL = 'https://generativelanguage.googleapis.com/v1beta/openai/'


def _provider() -> str:
    """openai (default) or gemini. Gemini is reached through its OpenAI-compatible endpoint, so one client serves both."""
    return (_env('ARZI_AI_PROVIDER', 'openai') or 'openai').strip().lower()


def _by_provider(openai_default: str, gemini_default: str) -> str:
    return gemini_default if _provider() == 'gemini' else openai_default


def _public_url() -> str:
    """Where citizens open the app, for tracking links: ARZI_PUBLIC_URL if set; on Render, the service's own address
    (Render sets RENDER_EXTERNAL_URL); otherwise this computer."""
    render = _env('RENDER_EXTERNAL_URL')
    return _env('ARZI_PUBLIC_URL') or (f"{render.rstrip('/')}/app" if render else 'http://localhost:8000/app')


# An .env copied from an older template still names OpenAI models; with Gemini those calls would fail.
OPENAI_MODEL_PREFIXES = ('gpt-', 'chatgpt', 'o1', 'o3', 'o4', 'text-embedding-', 'whisper')
GEMINI_DEFAULTS = {'llm_model': 'gemini-3.5-flash-lite', 'vision_model': 'gemini-3.5-flash-lite',
                   'asr_model': 'gemini-3.5-flash-lite', 'embed_model': 'gemini-embedding-001'}


@dataclass
class Settings:
    # ---- AI provider: openai or gemini (v0.5). Model names below default to the chosen provider's ----
    ai_provider: str = field(default_factory=_provider)
    openai_api_key: str | None = field(default_factory=lambda: _env('OPENAI_API_KEY'))
    gemini_api_key: str | None = field(default_factory=lambda: _env('GEMINI_API_KEY'))
    openai_base_url: str | None = field(default_factory=lambda: _env('OPENAI_BASE_URL', _by_provider(None, GEMINI_OPENAI_URL)))
    llm_model: str = field(default_factory=lambda: _env('ARZI_LLM_MODEL', _by_provider('gpt-4.1-mini', 'gemini-3.5-flash-lite')))
    vision_model: str = field(default_factory=lambda: _env('ARZI_VISION_MODEL', _env('ARZI_LLM_MODEL', _by_provider('gpt-4.1-mini', 'gemini-3.5-flash-lite'))))
    # speech on the provider: OpenAI's transcription models, or a Gemini model that listens to the audio in a chat call
    asr_model: str = field(default_factory=lambda: _env('ARZI_ASR_MODEL', _by_provider('gpt-4o-mini-transcribe', 'gemini-3.5-flash-lite')))
    asr_fallback_model: str | None = field(default_factory=lambda: _env('ARZI_ASR_FALLBACK_MODEL', _by_provider('whisper-1', None)))
    # ---- Gnani Prisma speech-to-text (v0.5): tried first for voice notes when a key is set ----
    gnani_api_key: str | None = field(default_factory=lambda: _env('GNANI_API_KEY'))
    gnani_url: str = field(default_factory=lambda: _env('ARZI_GNANI_URL', 'https://api.vachana.ai/stt/v3'))
    gnani_model: str = field(default_factory=lambda: _env('ARZI_GNANI_MODEL', 'prisma-v3.0'))
    gnani_language: str = field(default_factory=lambda: _env('ARZI_GNANI_LANGUAGE', 'hi-IN,en-IN'))
    gnani_format: str = field(default_factory=lambda: _env('ARZI_GNANI_FORMAT', 'codemix'))
    embed_model: str = field(default_factory=lambda: _env('ARZI_EMBED_MODEL', _by_provider('text-embedding-3-small', 'gemini-embedding-001')))
    llm_temperature: float | None = field(default_factory=lambda: float(_env('ARZI_LLM_TEMPERATURE')) if _env('ARZI_LLM_TEMPERATURE') else None)
    llm_timeout_s: float = field(default_factory=lambda: _f('ARZI_LLM_TIMEOUT_S', 30.0))
    # seconds to wait between AI calls (v0.5): 60/RPM keeps a free tier under its requests-per-minute limit
    llm_min_interval_s: float = field(default_factory=lambda: _f('ARZI_LLM_MIN_INTERVAL_S', 0.0))
    use_llm: bool = field(default_factory=lambda: _env('ARZI_USE_LLM', '1') == '1')

    # ---- embeddings: auto | openai | e5 | hash ----
    embed_provider: str = field(default_factory=lambda: _env('ARZI_EMBED_PROVIDER', 'auto'))

    # ---- storage ----
    db_url: str = field(default_factory=lambda: _env('ARZI_DB_URL', f"sqlite:///{BACKEND_DIR / 'arzi.db'}"))
    cache_dir: Path = field(default_factory=lambda: Path(_env('ARZI_CACHE_DIR', str(DATA_DIR / 'cache'))))
    vault_key: str | None = field(default_factory=lambda: _env('ARZI_VAULT_KEY'))
    public_base_url: str = field(default_factory=_public_url)
    rate_limit: bool = field(default_factory=lambda: _env('ARZI_RATE_LIMIT', '1') not in ('0', 'false', 'no'))
    # ---- integration API (v0.5): name:key pairs, comma-separated. With none set, the demo key works (see docs/API.md)
    # ---- officer accounts (v0.5): accounts = log in with a role and an office; open = a typed name (development only)
    auth_mode: str = field(default_factory=lambda: (_env('ARZI_AUTH', 'accounts') or 'accounts').lower())
    session_secret: str | None = field(default_factory=lambda: _env('ARZI_SESSION_SECRET'))
    session_hours: float = field(default_factory=lambda: _f('ARZI_SESSION_HOURS', 12.0))
    demo_accounts: bool = field(default_factory=lambda: _env('ARZI_DEMO_ACCOUNTS', '1') not in ('0', 'false', 'no'))
    partner_keys: str | None = field(default_factory=lambda: _env('ARZI_PARTNER_KEYS'))
    partner_demo_key: bool = field(default_factory=lambda: _env('ARZI_PARTNER_DEMO_KEY', '1') not in ('0', 'false', 'no'))
    partner_rate_per_min: int = field(default_factory=lambda: int(_env('ARZI_PARTNER_RATE', '120')))
    # a citizen's sealed phone number is deleted this many days after every problem in the complaint is resolved
    contact_retention_days: float = field(default_factory=lambda: _f('ARZI_CONTACT_RETENTION_DAYS', 30.0))

    # ---- jurisdiction ----
    district: str = field(default_factory=lambda: _env('ARZI_DISTRICT', 'Lucknow'))
    district_code: str = field(default_factory=lambda: _env('ARZI_DISTRICT_CODE', 'LKO'))

    # ---- decision thresholds (tune on the development split, never on the test split) ----
    # (v0.5) bounded memory: at most this many learned examples per problem sub-type (oldest retired first), and a
    # new example this similar to a learned one is not stored twice
    # (v0.6) the demo also files synthetic issues resolved over the last 90 days (data/demo_history.json)
    demo_history: bool = field(default_factory=lambda: _env('ARZI_DEMO_HISTORY', '1') not in ('0', 'false', 'no'))
    learn_cap: int = field(default_factory=lambda: int(_f('ARZI_LEARN_CAP', 200)))
    learn_dup_sim: float = field(default_factory=lambda: _f('ARZI_LEARN_DUP', 0.95))
    gate_threshold: float = field(default_factory=lambda: _f('ARZI_GATE_THRESHOLD', 0.5))   # tuned on the dev split, offline
    # adaptive (v0.5): routing by named checks, the keyword rules as a second reader, a critic only on disagreement;
    # legacy: the v0.4 gate (min of the reader's and the kNN's confidence, times the place score), kept for comparison
    routing_mode: str = field(default_factory=lambda: (_env('ARZI_ROUTING', 'adaptive') or 'adaptive').lower())
    critic: str = field(default_factory=lambda: (_env('ARZI_CRITIC', 'auto') or 'auto').lower())   # auto | off
    place_threshold: float = field(default_factory=lambda: _f('ARZI_PLACE_THRESHOLD', 0.75))
    knn_k: int = field(default_factory=lambda: int(_env('ARZI_KNN_K', '7')))
    knn_power: float = field(default_factory=lambda: _f('ARZI_KNN_POWER', 4.0))   # sharper weight for closer neighbours
    knn_min_sim: float = field(default_factory=lambda: _f('ARZI_KNN_MIN_SIM', 0.15))
    cluster_radius_km_urban: float = field(default_factory=lambda: _f('ARZI_CLUSTER_RADIUS_URBAN_KM', 1.5))
    cluster_radius_km_rural: float = field(default_factory=lambda: _f('ARZI_CLUSTER_RADIUS_RURAL_KM', 3.0))
    cluster_window_h: float = field(default_factory=lambda: _f('ARZI_CLUSTER_WINDOW_H', 96.0))
    # (merge, suggest) cosine thresholds per embedder; similarity scales differ between models
    cluster_thresholds: dict = field(default_factory=lambda: {
        'openai': (_f('ARZI_MERGE_OPENAI', 0.55), _f('ARZI_HINT_OPENAI', 0.42)),
        # provisional until `make tune` is run with a Gemini key (python -m eval.tune_thresholds); health says so
        'gemini': (_f('ARZI_MERGE_GEMINI', 0.80), _f('ARZI_HINT_GEMINI', 0.70)),
        'e5': (_f('ARZI_MERGE_E5', 0.86), _f('ARZI_HINT_E5', 0.82)),
        'hash': (_f('ARZI_MERGE_HASH', 0.45), _f('ARZI_HINT_HASH', 0.30)),
    })

    def __post_init__(self) -> None:
        self.warnings: list[str] = []
        if self.ai_provider != 'gemini':
            return
        for name, default in GEMINI_DEFAULTS.items():
            value = getattr(self, name) or ''
            if value.lower().startswith(OPENAI_MODEL_PREFIXES):
                self.warnings.append(f'{name.upper()} in .env is the OpenAI model {value}; using {default} with Gemini. '
                                     f'Remove the line from .env.')
                setattr(self, name, default)
        if (self.asr_fallback_model or '').lower().startswith(OPENAI_MODEL_PREFIXES):
            self.asr_fallback_model = None
        if self.openai_base_url and 'api.openai.com' in self.openai_base_url:
            self.warnings.append('OPENAI_BASE_URL points at OpenAI; using the Gemini endpoint. Remove the line from .env.')
            self.openai_base_url = GEMINI_OPENAI_URL

    @property
    def ai_api_key(self) -> str | None:
        return self.gemini_api_key if self.ai_provider == 'gemini' else self.openai_api_key

    @property
    def llm_enabled(self) -> bool:
        return bool(self.ai_api_key) and self.use_llm

    @property
    def provider_label(self) -> str:
        return 'Google Gemini' if self.ai_provider == 'gemini' else 'OpenAI'

    @property
    def speech_services(self) -> list[str]:
        """Who turns a voice note into text, in the order tried."""
        out = ['Gnani Prisma'] if self.gnani_api_key else []
        return out + ([self.provider_label] if self.llm_enabled else [])

    @property
    def outside_ai_services(self) -> list[str]:
        """Every outside service that receives a citizen's words, voice or photo (named in the privacy notice)."""
        return list(dict.fromkeys(self.speech_services + ([self.provider_label] if self.llm_enabled else [])))

    def thresholds_tuned(self, embedder: str) -> bool:
        """The hash embedder's cut-offs were tuned on the development split; others only when set in .env."""
        return embedder == 'hash' or bool(_env(f'ARZI_MERGE_{embedder.upper()}'))


settings = Settings()

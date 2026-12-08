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


@dataclass
class Settings:
    # ---- OpenAI (the only paid provider) ----
    openai_api_key: str | None = field(default_factory=lambda: _env('OPENAI_API_KEY'))
    openai_base_url: str | None = field(default_factory=lambda: _env('OPENAI_BASE_URL'))
    llm_model: str = field(default_factory=lambda: _env('ARZI_LLM_MODEL', 'gpt-4.1-mini'))
    vision_model: str = field(default_factory=lambda: _env('ARZI_VISION_MODEL', _env('ARZI_LLM_MODEL', 'gpt-4.1-mini')))
    asr_model: str = field(default_factory=lambda: _env('ARZI_ASR_MODEL', 'gpt-4o-mini-transcribe'))
    asr_fallback_model: str = field(default_factory=lambda: _env('ARZI_ASR_FALLBACK_MODEL', 'whisper-1'))
    embed_model: str = field(default_factory=lambda: _env('ARZI_EMBED_MODEL', 'text-embedding-3-small'))
    llm_temperature: float | None = field(default_factory=lambda: float(_env('ARZI_LLM_TEMPERATURE')) if _env('ARZI_LLM_TEMPERATURE') else None)
    llm_timeout_s: float = field(default_factory=lambda: _f('ARZI_LLM_TIMEOUT_S', 30.0))
    use_llm: bool = field(default_factory=lambda: _env('ARZI_USE_LLM', '1') == '1')

    # ---- embeddings: auto | openai | e5 | hash ----
    embed_provider: str = field(default_factory=lambda: _env('ARZI_EMBED_PROVIDER', 'auto'))

    # ---- storage ----
    db_url: str = field(default_factory=lambda: _env('ARZI_DB_URL', f"sqlite:///{BACKEND_DIR / 'arzi.db'}"))
    cache_dir: Path = field(default_factory=lambda: Path(_env('ARZI_CACHE_DIR', str(DATA_DIR / 'cache'))))
    vault_key: str | None = field(default_factory=lambda: _env('ARZI_VAULT_KEY'))
    public_base_url: str = field(default_factory=lambda: _env('ARZI_PUBLIC_URL', 'http://localhost:8000/app'))
    rate_limit: bool = field(default_factory=lambda: _env('ARZI_RATE_LIMIT', '1') not in ('0', 'false', 'no'))
    # ---- integration API (v0.5): name:key pairs, comma-separated. With none set, the demo key works (see docs/API.md)
    partner_keys: str | None = field(default_factory=lambda: _env('ARZI_PARTNER_KEYS'))
    partner_demo_key: bool = field(default_factory=lambda: _env('ARZI_PARTNER_DEMO_KEY', '1') not in ('0', 'false', 'no'))
    partner_rate_per_min: int = field(default_factory=lambda: int(_env('ARZI_PARTNER_RATE', '120')))
    # a citizen's sealed phone number is deleted this many days after every problem in the complaint is resolved
    contact_retention_days: float = field(default_factory=lambda: _f('ARZI_CONTACT_RETENTION_DAYS', 30.0))

    # ---- jurisdiction ----
    district: str = field(default_factory=lambda: _env('ARZI_DISTRICT', 'Lucknow'))
    district_code: str = field(default_factory=lambda: _env('ARZI_DISTRICT_CODE', 'LKO'))

    # ---- decision thresholds (tune on the development split, never on the test split) ----
    gate_threshold: float = field(default_factory=lambda: _f('ARZI_GATE_THRESHOLD', 0.5))   # tuned on the dev split, offline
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
        'e5': (_f('ARZI_MERGE_E5', 0.86), _f('ARZI_HINT_E5', 0.82)),
        'hash': (_f('ARZI_MERGE_HASH', 0.45), _f('ARZI_HINT_HASH', 0.30)),
    })

    @property
    def llm_enabled(self) -> bool:
        return bool(self.openai_api_key) and self.use_llm


settings = Settings()

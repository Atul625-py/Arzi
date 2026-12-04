import os
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
os.environ['OPENAI_API_KEY'] = ''          # tests never call the real API
os.environ['ARZI_EMBED_PROVIDER'] = 'hash'


@pytest.fixture()
def tmp_settings(tmp_path):
    from arzi.config import Settings
    s = Settings()
    s.openai_api_key = None
    s.embed_provider = 'hash'
    s.db_url = f'sqlite:///{tmp_path / "test.db"}'
    s.cache_dir = tmp_path / 'cache'
    return s


@pytest.fixture()
def service(tmp_settings):
    from arzi.service import ArziService
    return ArziService(tmp_settings)

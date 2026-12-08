import os
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
os.environ['OPENAI_API_KEY'] = ''          # tests never call the real API
os.environ['ARZI_EMBED_PROVIDER'] = 'hash'
os.environ['ARZI_DEMO_HISTORY'] = '0'     # faster; tests/test_time_to_fix.py turns the synthetic history on
os.environ['ARZI_AUTH'] = 'open'          # most tests act as an officer by name; tests/test_accounts.py covers logins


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

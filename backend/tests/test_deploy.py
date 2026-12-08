"""Running Arzi on a public server (v0.6, built at the hackathon on 9 Dec 2026).

On a public deployment the demo accounts' password is printed on the login page, so anyone can log in as the nodal
officer. ARZI_ALLOW_ADMIN=0 (set by render.yaml) must stop them clearing or reloading the demo data, and the console
must be told so it can say why. Tracking links in the (simulated) SMS must point at the server's own address."""
import pytest
from fastapi.testclient import TestClient

import arzi.api as A
from arzi.accounts import DEMO_PASSWORD
from arzi.config import Settings
from arzi.service import ArziService


@pytest.fixture()
def client(tmp_settings):
    tmp_settings.auth_mode = 'accounts'
    A.svc = ArziService(tmp_settings)
    A.limit_login.hits.clear()
    yield TestClient(A.app)
    A.svc = None


def nodal(client):
    r = client.post('/api/login', json={'username': 'nodal', 'password': DEMO_PASSWORD})
    assert r.status_code == 200
    return {'Authorization': f"Bearer {r.json()['token']}"}


def test_tracking_links_use_the_render_address(monkeypatch):
    monkeypatch.delenv('ARZI_PUBLIC_URL', raising=False)
    monkeypatch.delenv('RENDER_EXTERNAL_URL', raising=False)
    assert Settings().public_base_url == 'http://localhost:8000/app'
    monkeypatch.setenv('RENDER_EXTERNAL_URL', 'https://arzi-test.onrender.com/')
    assert Settings().public_base_url == 'https://arzi-test.onrender.com/app'
    monkeypatch.setenv('ARZI_PUBLIC_URL', 'https://arzi.example.org/app')      # an explicit setting always wins
    assert Settings().public_base_url == 'https://arzi.example.org/app'


def test_public_server_refuses_reset_and_seed(client, monkeypatch):
    monkeypatch.setenv('ARZI_ALLOW_ADMIN', '0')
    assert client.get('/api/health').json()['admin_tools'] is False
    h = nodal(client)
    for path in ('/api/admin/reset', '/api/admin/seed-demo'):
        r = client.post(path, headers=h)
        assert r.status_code == 403
        assert 'turned off on this server' in r.json()['detail']


def test_rehearsal_server_keeps_reset_and_seed(client, monkeypatch):
    monkeypatch.delenv('ARZI_ALLOW_ADMIN', raising=False)
    assert client.get('/api/health').json()['admin_tools'] is True
    assert client.post('/api/admin/reset', headers=nodal(client)).status_code == 200

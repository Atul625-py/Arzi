"""Officer accounts (v0.5, built at the hackathon on the night of 8-9 Dec 2026).

The mentor's question was "no authentication at all: how do you stop fake users?". Officers now log in: passwords are
stored only as salted PBKDF2 hashes, a login returns a signed session token that expires, the role and the office
come from the account (a desk officer cannot pick another desk), and logging out ends the officer's sessions. Demo
accounts exist only for the demo, are marked as demo, and can be turned off. Citizens do not log in."""
import time

import pytest
from fastapi.testclient import TestClient

import arzi.api as A
from arzi.accounts import DEMO_PASSWORD, Sessions, check_password, hash_password
from arzi.service import ArziService
from arzi.store import Officer


@pytest.fixture()
def accounts_settings(tmp_settings):
    tmp_settings.auth_mode = 'accounts'
    return tmp_settings


@pytest.fixture()
def client(accounts_settings):
    A.svc = ArziService(accounts_settings)
    A.limit_login.hits.clear()
    yield TestClient(A.app)
    A.svc = None


def login(client, username, password=DEMO_PASSWORD):
    r = client.post('/api/login', json={'username': username, 'password': password})
    return r


def bearer(token):
    return {'Authorization': f'Bearer {token}'}


def test_passwords_are_stored_only_as_salted_hashes(client):
    a, b = hash_password('correct horse'), hash_password('correct horse')
    assert a != b and a.startswith('pbkdf2_sha256$')                 # a fresh salt each time
    assert check_password('correct horse', a) and not check_password('wrong horse', a)
    with A.svc.Session() as db:
        rows = db.query(Officer).all()
    assert rows and all(DEMO_PASSWORD not in o.password_hash for o in rows)
    assert all(check_password(DEMO_PASSWORD, o.password_hash) for o in rows)


def test_officer_endpoints_need_a_login_and_a_wrong_password_is_refused(client):
    assert client.get('/api/queue').status_code == 401
    assert client.get('/api/queue', headers={'X-Arzi-Officer': 'Anyone'}).status_code == 401   # a typed name is not enough
    assert login(client, 'nodal', 'not-the-password').status_code == 401
    assert login(client, 'nobody', 'whatever-it-is').status_code == 401
    r = login(client, 'nodal')
    assert r.status_code == 200
    body = r.json()
    assert body['role'] == 'district' and body['demo'] is True and body['expires'] > time.time()
    assert client.get('/api/queue', headers=bearer(body['token'])).status_code == 200
    me = client.get('/api/me', headers=bearer(body['token'])).json()
    assert me['name'] == 'Nodal officer (demo)' and me['auth'] == 'accounts'
    actions = [e['action'] for e in client.get('/api/audit?n=10', headers=bearer(body['token'])).json()['entries']]
    assert 'login' in actions and 'login_failed' in actions


def test_a_desk_account_works_at_its_own_office_only(client):
    A.svc.seed_demo()
    tok = login(client, 'mvvnl').json()['token']
    q = client.get('/api/queue', headers=bearer(tok)).json()
    assert q['desk']['office_id'] == 'mvvnl_lko'                                     # from the account, with no header at all
    assert all(i['office']['office_id'] == 'mvvnl_lko' for i in q['issues'])
    r = client.get('/api/queue', headers={**bearer(tok), 'X-Arzi-Desk': 'jalkal_lko'})
    assert r.status_code == 403                                         # cannot pick another desk
    # the district cell may still look at one desk as a view
    nodal = login(client, 'nodal').json()['token']
    q2 = client.get('/api/queue', headers={**bearer(nodal), 'X-Arzi-Desk': 'jalkal_lko'}).json()
    assert q2['desk']['office_id'] == 'jalkal_lko'
    # a desk cannot change another office's issue; the actor in the log is the account's name and desk
    other = next(i for i in client.get('/api/queue', headers=bearer(nodal)).json()['issues']
                 if i['office']['office_id'] != 'mvvnl_lko' and not i['emergency'])
    assert client.post(f"/api/issues/{other['id']}/update", headers=bearer(tok),
                       json={'text': 'Team sent', 'status': 'in_progress'}).status_code == 403
    mine = next(i for i in q['issues'] if not i['emergency'])
    assert client.post(f"/api/issues/{mine['id']}/update", headers=bearer(tok),
                       json={'text': 'Line crew sent to the feeder', 'status': 'in_progress'}).status_code == 200
    actors = [e['actor'] for e in client.get('/api/audit?n=5', headers=bearer(nodal)).json()['entries']]
    assert 'MVVNL desk officer (demo) (MVVNL desk)' in actors


def test_sessions_expire_cannot_be_forged_and_end_at_logout(client):
    s = Sessions(b'k' * 32, hours=-1)
    tok, _ = s.issue('nodal')
    assert s.verify(tok) is None                                        # expired
    good = Sessions(b'k' * 32, hours=1)
    tok, _ = good.issue('nodal')
    assert good.verify(tok)['u'] == 'nodal'
    assert good.verify(tok[:-2] + ('00' if tok[-2:] != '00' else '11')) is None   # signature changed
    assert Sessions(b'x' * 32).verify(tok) is None                     # signed with another secret
    body = tok.split('.')[0]
    assert good.verify(body.replace(body[2], 'A' if body[2] != 'A' else 'B') + '.' + tok.split('.')[1]) is None

    t1 = login(client, 'nodal').json()['token']
    assert client.post('/api/logout', headers=bearer(t1)).status_code == 200
    assert client.get('/api/queue', headers=bearer(t1)).status_code == 401   # ended
    t2 = login(client, 'nodal').json()['token']
    assert client.get('/api/queue', headers=bearer(t2)).status_code == 200


def test_demo_accounts_are_marked_and_can_be_turned_off(accounts_settings, tmp_path):
    svc = ArziService(accounts_settings)
    demo = svc.health()['auth']['demo_accounts']
    assert {d['username'] for d in demo} == {'nodal', 'mvvnl', 'jalkal', 'nagarnigam'}
    assert all(d['demo'] and '(demo)' in d['name'] for d in demo)
    with pytest.raises(ValueError):
        svc.add_account('short', 'Short Password', 'desk', 'mvvnl_lko', 'abc')
    with pytest.raises(ValueError):
        svc.add_account('lost', 'Unknown Office', 'desk', 'no_such_office', 'long enough password')
    svc.add_account('ravi', 'Ravi Kumar', 'desk', 'mvvnl_lko', 'a long enough password')
    assert svc.login('ravi', 'a long enough password')['demo'] is False

    accounts_settings.demo_accounts = False
    accounts_settings.db_url = f'sqlite:///{tmp_path / "nodemo.db"}'
    fresh = ArziService(accounts_settings)
    assert fresh.health()['auth']['demo_accounts'] == [] and fresh.list_accounts() == []


def test_admin_tools_need_the_district_cell_and_a_reset_keeps_accounts(client):
    desk_tok = login(client, 'jalkal').json()['token']
    assert client.post('/api/admin/reset', headers=bearer(desk_tok)).status_code == 403
    assert client.post('/api/admin/reset').status_code == 401
    nodal = login(client, 'nodal').json()['token']
    assert client.post('/api/admin/reset', headers=bearer(nodal)).status_code == 200
    assert client.get('/api/me', headers=bearer(nodal)).status_code == 200   # accounts and sessions survive a reset


def test_open_mode_is_for_development_and_has_no_logins(tmp_settings):
    A.svc = ArziService(tmp_settings)                                   # conftest runs tests in open mode
    try:
        cl = TestClient(A.app)
        assert cl.get('/api/queue', headers={'X-Arzi-Officer': 'Asha'}).status_code == 200
        assert cl.post('/api/login', json={'username': 'nodal', 'password': DEMO_PASSWORD}).status_code == 400
        assert A.svc.health()['auth'] == {'mode': 'open', 'session_hours': 12.0, 'demo_accounts': []}
    finally:
        A.svc = None

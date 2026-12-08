"""Desk views (v0.5, built at the hackathon on 8 Dec 2026).

A desk is the office an officer works at. Lists show that office only; a desk changes only its own issues, decides
only connected problems that involve it, opens contacts only for its own complaints, and leaves routing of unassigned
complaints to the district grievance cell. Every officer screen reads one database, so a change made at one desk is
what the other desks read next. A desk is a view chosen in the console, not a login (officers share one token)."""
import pytest
from fastapi.testclient import TestClient

import arzi.api as A
from arzi.service import ArziService


@pytest.fixture()
def client(tmp_settings):
    A.svc = ArziService(tmp_settings)
    A.svc.seed_demo()            # synthetic demo data: includes a power cut and no water in Mahanagar
    yield TestClient(A.app)
    A.svc = None


def H(desk=None, name='Asha'):
    h = {'X-Arzi-Officer': name}
    if desk:
        h['X-Arzi-Desk'] = desk
    return h


def power_water(client, desk=None):
    inc = client.get('/api/incidents', headers=H(desk)).json()['incidents']
    return next(i for i in inc if i['link_id'] == 'POWER-WATER')


def test_each_desk_sees_only_its_own_issues(client):
    everyone = client.get('/api/queue', headers=H()).json()
    mvvnl = client.get('/api/queue', headers=H('mvvnl_lko')).json()
    jalkal = client.get('/api/queue', headers=H('jalkal_lko')).json()
    assert {i['office']['office_id'] for i in mvvnl['issues']} == {'mvvnl_lko'}
    assert {i['office']['office_id'] for i in jalkal['issues']} == {'jalkal_lko'}
    assert len(everyone['issues']) > len(mvvnl['issues']) + len(jalkal['issues'])
    assert mvvnl['desk']['office_id'] == 'mvvnl_lko' and everyone['desk'] is None
    assert mvvnl['stats']['open_issues'] == len(mvvnl['issues'])


def test_a_connected_problem_shows_at_both_desks_and_not_at_others(client):
    a, b = power_water(client, 'mvvnl_lko'), power_water(client, 'jalkal_lko')
    assert a['id'] == b['id'] and {x['office_id'] for x in a['issues']} == {'mvvnl_lko', 'jalkal_lko'}
    others = client.get('/api/incidents', headers=H('nn_lko_sanitation')).json()['incidents']
    assert all(i['link_id'] != 'POWER-WATER' for i in others)
    assert client.get('/api/queue', headers=H('mvvnl_lko')).json()['incidents_suggested'] >= 1


def test_a_decision_at_one_desk_is_what_the_other_desk_reads_next(client):
    inc = power_water(client, 'mvvnl_lko')
    r = client.post(f"/api/incidents/{inc['id']}/decision", headers=H('mvvnl_lko', 'Ravi'), json={'action': 'confirm'})
    assert r.status_code == 200
    seen = power_water(client, 'jalkal_lko')
    assert seen['status'] == 'confirmed' and seen['decided_by'] == 'Ravi (MVVNL desk)'
    audit = client.get('/api/audit', headers=H()).json()
    assert any(e['actor'] == 'Ravi (MVVNL desk)' and e['action'] == 'incident_confirmed' for e in audit['entries'])


def test_a_desk_cannot_decide_a_connected_problem_it_is_not_part_of(client):
    inc = power_water(client)
    r = client.post(f"/api/incidents/{inc['id']}/decision", headers=H('nn_lko_sanitation'),
                    json={'action': 'reject', 'reason': 'not ours'})
    assert r.status_code == 403 and power_water(client)['status'] == 'suggested'


def test_a_desk_updates_only_its_own_issues(client):
    inc = power_water(client)
    water = next(x for x in inc['issues'] if x['office_id'] == 'jalkal_lko')
    r = client.post(f"/api/issues/{water['id']}/update", headers=H('mvvnl_lko'),
                    json={'text': 'Pump fixed', 'status': 'in_progress'})
    assert r.status_code == 403 and 'Jal Kal' in r.json()['detail']
    r = client.post(f"/api/issues/{water['id']}/update", headers=H('jalkal_lko'),
                    json={'text': 'Team sent to the pump house', 'status': 'in_progress'})
    assert r.status_code == 200
    seen = power_water(client, 'mvvnl_lko')     # the other desk sees the new status of the linked issue
    assert next(x for x in seen['issues'] if x['office_id'] == 'jalkal_lko')['status'] == 'in_progress'
    r = client.post(f"/api/issues/{water['id']}/update", headers=H(),
                    json={'text': 'District cell follow-up', 'status': 'in_progress'})
    assert r.status_code == 200                  # the district grievance cell can update any issue


def test_routing_waits_for_the_district_cell_and_contacts_stay_with_the_desk(client):
    items = client.get('/api/review', headers=H()).json()
    if items:
        r = client.post(f"/api/review/{items[0]['item_id']}/decision", headers=H('mvvnl_lko'),
                        json={'action': 'route', 'office_id': 'mvvnl_lko'})
        assert r.status_code == 403 and 'district grievance cell' in r.json()['detail']
    q = client.get('/api/queue', headers=H('jalkal_lko')).json()['issues'][0]
    item = client.get(f"/api/issues/{q['id']}", headers=H()).json()['members'][0]['item_id']
    assert client.post(f'/api/items/{item}/contact', headers=H('mvvnl_lko'), json={'reason': 'to call back'}).status_code == 403


def test_an_unknown_desk_is_refused_and_an_empty_one_is_the_district_cell(client):
    assert client.get('/api/queue', headers=H('no_such_office')).status_code == 400
    assert client.get('/api/queue', headers={'X-Arzi-Officer': 'Asha', 'X-Arzi-Desk': ''}).json()['desk'] is None

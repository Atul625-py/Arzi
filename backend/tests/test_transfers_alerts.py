"""Transfers, alerts for the nodal officer and analytics (v0.5, built at the hackathon on 9 Dec 2026).

A desk that receives a complaint that is not its own transfers it, with a reason; the move is logged, the citizens are
told, the new office gets a fresh time limit, and the move is learned. Two or more transfers, a missed time limit, an
urgent issue due within a day, or a "not fixed" from a citizen raise an alert for the district nodal officer."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import arzi.api as A
from arzi.service import ArziService
from arzi.store import Feedback, Issue, now


@pytest.fixture()
def client(tmp_settings):
    A.svc = ArziService(tmp_settings)
    A.svc.seed_demo()
    yield TestClient(A.app)
    A.svc = None


def H(desk=None):
    return {'X-Arzi-Officer': 'Ravi', **({'X-Arzi-Desk': desk} if desk else {})}


def water_issue(client):
    return next(i for i in client.get('/api/queue', headers=H()).json()['issues'] if i['label'] == 'Water outage')


def test_a_desk_transfers_a_complaint_that_is_not_its_own(client):
    iss = water_issue(client)
    owner = iss['office']['office_id']
    r = client.post(f"/api/issues/{iss['id']}/transfer", headers=H('mvvnl_lko'),
                    json={'office_id': 'nn_lko_engineering', 'reason': 'Not ours: this is a water problem'})
    assert r.status_code == 403                                          # only the owning desk or the district cell
    r = client.post(f"/api/issues/{iss['id']}/transfer", headers=H(owner), json={'office_id': 'nn_lko_engineering', 'reason': 'short'})
    assert r.status_code == 400                                          # a reason is required
    before = len(A.svc.engine.memory.items)
    r = client.post(f"/api/issues/{iss['id']}/transfer", headers=H(owner),
                    json={'office_id': 'nn_lko_engineering', 'reason': 'The pipe burst under a road the Nagar Nigam is digging'})
    assert r.status_code == 200 and r.json()['transfers'] == 1 and not r.json()['nodal_alert']
    d = client.get(f"/api/issues/{iss['id']}", headers=H()).json()
    assert d['office']['office_id'] == 'nn_lko_engineering' and 'Transferred from' in d['updates'][0]['text']
    assert len(A.svc.engine.memory.items) == before + 1                 # the move is learned
    assert any(i['id'] == iss['id'] for i in client.get('/api/queue', headers=H('nn_lko_engineering')).json()['issues'])
    audit = client.get('/api/audit', headers=H()).json()['entries']
    assert any(e['action'] == 'issue_transferred' and e['actor'] == f'Ravi ({A.svc._office(owner)["short_en"]} desk)' for e in audit)


def test_two_transfers_alert_the_nodal_officer(client):
    iss = water_issue(client)
    client.post(f"/api/issues/{iss['id']}/transfer", headers=H(), json={'office_id': 'nn_lko_engineering', 'reason': 'Road digging broke the pipe'})
    r = client.post(f"/api/issues/{iss['id']}/transfer", headers=H(), json={'office_id': 'jalkal_lko', 'reason': 'Back to Jal Kal: it is their main'})
    assert r.json()['transfers'] == 2 and r.json()['nodal_alert']
    al = client.get('/api/alerts', headers=H()).json()
    a = next(x for x in al['alerts'] if x['issue_id'] == iss['id'] and x['kind'] == 'transfers')
    assert 'Moved between departments 2 times' in a['text'] and '→' in a['text'] and 'simulated' in al['note']
    assert client.get('/api/queue', headers=H()).json()['alerts_count'] >= 1


def test_overdue_and_reopened_issues_raise_alerts(client):
    iss = water_issue(client)
    with A.svc.Session() as db:
        found = db.get(Issue, iss['id'])
        found.sla_due = now() - timedelta(hours=5)
        c = found.items[0].complaint
        db.add(Feedback(complaint_id=c.id, ticket_no=c.ticket_no or 'T', issue_id=found.id, resolved=False))   # "not fixed"
        db.commit()
    kinds = {a['kind'] for a in client.get('/api/alerts', headers=H()).json()['alerts'] if a['issue_id'] == iss['id']}
    assert 'overdue' in kinds and 'reopened' in kinds


def test_analytics_per_office(client):
    iss = water_issue(client)
    client.post(f"/api/issues/{iss['id']}/update", headers=H(), json={'text': 'Pump repaired', 'status': 'resolved'})
    a = client.get('/api/analytics', headers=H()).json()
    assert a['days'] == 14 and len(a['daily']) == 14 and a['top_problems'] and a['top_places']
    jal = next(r for r in a['offices'] if r['office_id'] == 'jalkal_lko')
    assert jal['resolved_7d'] >= 1 and jal['median_hours_to_resolve'] is not None
    one = client.get('/api/analytics', headers=H('mvvnl_lko')).json()
    assert {r['office_id'] for r in one['offices']} <= {'mvvnl_lko'} and one['desk']['office_id'] == 'mvvnl_lko'

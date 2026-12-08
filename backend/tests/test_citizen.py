"""Journeys the citizen app depends on: instant preview, place list, phone at filing, private tracking, feedback."""
import pytest

from arzi.service import Conflict, Forbidden

WATER = 'Gomti Nagar mein chaar din se paani nahi aa raha hai, buzurg log pareshan hain'


def test_preview_is_instant_and_saves_nothing(service):
    before = service.health()['counts']['complaints']
    p = service.preview(WATER)
    first = p['issues'][0]
    assert p['source'] == 'rules' and first['category'] == 'water_supply'
    assert first['place']['name'] == 'Gomti Nagar' and first['duration_days'] == 4
    assert 'बुज़ुर्ग' in ''.join(first['vulnerable_hi']) or first['vulnerable'] == ['elderly']
    assert service.health()['counts']['complaints'] == before          # nothing was saved
    wire = service.preview('Charbagh ke paas sadak par bijli ka taar gira hua hai')
    assert {c['number'] for c in wire['emergency']['contacts']} >= {'112', '1912'}
    assert service.preview('hi')['issues'] == []


def test_place_list_for_the_picker(service):
    rows = service.places()
    names = {r['name'] for r in rows}
    assert 'Vinay Khand, Gomti Nagar' in names
    assert len([r for r in rows if not r['id'].startswith('lgd_')]) == 35   # hand-made rows (LGD imports come on top)
    assert rows[0]['kind'] in ('sector', 'village')                       # most specific places first


def test_phone_typed_at_filing_is_sealed(service):
    d = service.create_draft(WATER)
    with pytest.raises(ValueError):
        service.confirm_draft(d['draft_id'], phone='12345')
    ack = service.confirm_draft(d['draft_id'], phone='+91 98765-43210')
    assert ack['has_phone'] and '98765' not in str(service.queue())
    out = service.open_contact(ack['items'][0]['item_id'], 'officer', 'confirm the exact lane')
    assert out['phones'] == ['98765 43210']


def test_emergency_can_add_a_phone_after_filing(service):
    d = service.create_draft('Charbagh ke paas sadak par bijli ka taar gira hua hai')
    assert d['ticket_no']                                                 # filed at once
    ack = service.confirm_draft(d['draft_id'], phone='9876543210')
    assert ack['ticket_no'] == d['ticket_no'] and ack['has_phone']


def test_tracking_needs_the_code_from_the_sms(service):
    d = service.create_draft(WATER)
    ack = service.confirm_draft(d['draft_id'])
    key, ticket = ack['track_key'], ack['ticket_no']
    assert len(key) == 6 and f'#/t/{ticket}?k={key}' in ack['track_url'] and key in ack['message_hi']
    with pytest.raises(Forbidden):
        service.track(ticket)
    with pytest.raises(Forbidden):
        service.track(ticket, 'AAAAAA')
    t = service.track(ticket, key.lower())                                # case does not matter
    assert t['ticket_no'] == ticket and not t['resolved'] and t['feedback'] is None


def test_not_fixed_reopens_the_issue_for_everyone(service):
    service.seed_demo()
    d = service.create_draft(WATER)
    ack = service.confirm_draft(d['draft_id'])
    issue_id, key, ticket = ack['items'][0]['issue_id'], ack['track_key'], ack['ticket_no']
    with pytest.raises(Conflict):
        service.feedback(ticket, key, False)                              # not resolved yet
    service.post_update(issue_id, 'EE', 'Pump repaired', 'resolved')
    assert service.track(ticket, key)['resolved']
    out = service.feedback(ticket, key, False, 'Abhi bhi paani nahi aa raha, mera number 9876543210')
    assert out['reopened'] == [issue_id]
    row = next(i for i in service.queue()['issues'] if i['id'] == issue_id)
    assert row['status'] == 'open' and row['reopened']
    detail = service.issue_detail(issue_id)
    assert detail['feedback']['not_fixed'] == 1 and '9876543210' not in str(detail['feedback'])
    assert any(e['kind'] == 'reopened' for e in service.track(ticket, key)['events'])


def test_citizen_api_endpoints(tmp_settings, monkeypatch):
    from fastapi.testclient import TestClient

    from arzi import api
    monkeypatch.setattr(api, 'settings', tmp_settings)
    with TestClient(api.app) as cl:
        assert cl.post('/api/preview', json={'text': WATER}).json()['issues'][0]['category'] == 'water_supply'
        places = cl.get('/api/places').json()
        assert len([x for x in places if not x['id'].startswith('lgd_')]) == 35   # plus any villages imported from LGD
        d = cl.post('/api/drafts/text', json={'text': WATER}).json()
        ack = cl.post(f"/api/drafts/{d['draft_id']}/confirm", json={'phone': '9876543210'}).json()
        assert cl.get(f"/api/track/{ack['ticket_no']}").status_code == 403
        assert cl.get(f"/api/track/{ack['ticket_no']}", params={'k': ack['track_key']}).status_code == 200
        bad = cl.post(f"/api/drafts/{d['draft_id']}/confirm", json={'phone': '123'})
        assert bad.status_code == 400 and '10 digits' in bad.json()['detail']   # a wrong number is always refused
        r = cl.post(f"/api/track/{ack['ticket_no']}/feedback", json={'k': ack['track_key'], 'resolved': True})
        assert r.status_code == 409                                       # nothing resolved yet


def test_rate_limit_stops_a_flood(tmp_settings, monkeypatch):
    from fastapi.testclient import TestClient

    from arzi import api
    monkeypatch.setattr(api, 'settings', tmp_settings)
    api.app.dependency_overrides[api.limit_preview] = api.RateLimit(3, 60)
    try:
        with TestClient(api.app) as cl:
            codes = [cl.post('/api/preview', json={'text': WATER}).status_code for _ in range(5)]
    finally:
        api.app.dependency_overrides.clear()
    assert codes == [200, 200, 200, 429, 429]

"""End-to-end journeys through the service layer (the API is a thin wrapper)."""
import json

import pytest

from arzi.service import Conflict

DEMO = ('Gomti Nagar mein chaar din se paani nahi aa raha hai. Kai gharon mein paani ki supply band hai aur buzurg '
        'logon ko bahut dikkat ho rahi hai. Mera number 98765 43210 hai.')


def test_demo_complaint_joins_the_gomti_nagar_issue(service):
    service.seed_demo()
    d = service.create_draft(DEMO)
    assert d['lane'] == 'route' and '[PHONE_1]' in d['text_masked'] and '98765' not in d['text_masked']
    assert 'जलकल' in d['readback']['speak_hi']
    ack = service.confirm_draft(d['draft_id'])
    item = ack['items'][0]
    assert item['office']['office_id'] == 'jalkal_lko' and item['others_reported'] >= 4
    assert 'और लोगों ने यही समस्या' in ack['message_hi']


def test_dirty_water_is_kept_apart(service):
    service.seed_demo()
    q = service.queue()
    labels = {(i['label'], i['place_name']) for i in q['issues']}
    assert ('Water outage', 'Gomti Nagar') in labels
    assert ('Dirty or contaminated water', 'Gomti Nagar') in labels


def test_emergency_is_filed_without_waiting(service):
    d = service.create_draft('Charbagh mein sadak par bijli ka taar gira hai')
    assert d['ticket_no'] and d['emergency']['contacts'][0]['number'] == '112'
    q = service.queue()
    assert q['issues'][0]['priority'] == 'P0'


def test_clarify_then_route(service):
    d = service.create_draft('Teen din se bijli nahi hai')
    assert d['lane'] == 'clarify' and d['followup']['field'] == 'place'
    d2 = service.answer_draft(d['draft_id'], 'place', 'Jankipuram')
    assert d2['lane'] == 'route'
    ack = service.confirm_draft(d['draft_id'])
    assert ack['items'][0]['office']['office_id'] == 'mvvnl_lko'


def test_redirect_needs_explicit_insist(service):
    d = service.create_draft('Mere bhai ka high court mein case chal raha hai')
    assert d['lane'] == 'redirect'
    with pytest.raises(Conflict):
        service.confirm_draft(d['draft_id'])
    ack = service.confirm_draft(d['draft_id'], insist=True)
    assert ack['items'][0]['status'] == 'needs_review'


def test_review_decision_teaches_memory_and_routes(service):
    service.seed_demo()
    d = service.create_draft('Alambagh mein highway par bade gaddhe hain', synthetic=True)   # rule: a person confirms
    service.confirm_draft(d['draft_id'], insist=True)
    review = service.review_queue()
    target = next(r for r in review if r['place'] and r['place'].get('area_type') in ('urban', 'rural'))
    before = len(service.engine.memory.items)
    res = service.review_decision(target['item_id'], 'route', 'tester', office_id=target['top3'][0]['office_id'],
                                  category=target['category'], reason='checked')
    assert res['status'] == 'routed' and res['issue_id']
    assert len(service.engine.memory.items) == before + 1


def test_review_signals_show_both_knn_numbers(service):
    """Legacy gate (kept for comparison): when the two keys disagree, reviewers see both kNN numbers."""
    service.s.routing_mode = 'legacy'
    service.seed_demo()
    item = next(r for r in service.review_queue() if r['signals'] and not r['signals']['agree']
                and r['signals']['knn_category'] and r['signals']['model_category'])
    s = item['signals']
    assert s['knn_category'] != s['model_category']
    assert s['knn_top_share'] > s['p_knn']          # the top type got more of the vote than the reader's type
    assert item['confidence'] <= s['p_knn']          # the gate used the support for the reader's type


def test_update_reaches_every_linked_citizen(service):
    service.seed_demo()
    iss = next(i for i in service.queue()['issues'] if i['label'] == 'Water outage')
    res = service.post_update(iss['id'], 'EE', 'Pump repaired', 'resolved')
    assert res['notified_citizens'] == iss['member_count']
    assert all(i['id'] != iss['id'] for i in service.queue()['issues'])


def test_contact_details_need_a_reason_and_are_logged(service):
    d = service.create_draft(DEMO)
    ack = service.confirm_draft(d['draft_id'])
    with pytest.raises(ValueError):
        service.open_contact(ack['items'][0]['item_id'], 'officer', '')
    out = service.open_contact(ack['items'][0]['item_id'], 'officer', 'confirm the exact lane')
    assert out['phones'] == ['98765 43210']
    tail = service.audit_tail(5)
    assert tail['chain_ok'] and tail['entries'][0]['action'] == 'pii_viewed'


def test_no_personal_data_in_officer_views(service):
    service.seed_demo()
    service.confirm_draft(service.create_draft(DEMO)['draft_id'])
    blob = json.dumps([service.queue(), service.review_queue(), service.map_data()], ensure_ascii=False)
    assert '98765' not in blob


def test_api_smoke(tmp_settings, monkeypatch):
    from fastapi.testclient import TestClient

    from arzi import api
    monkeypatch.setattr(api, 'settings', tmp_settings)
    with TestClient(api.app) as cl:
        assert cl.get('/api/health').json()['ok']
        d = cl.post('/api/drafts', data={'text': DEMO}).json()
        assert d['lane'] == 'route'
        assert cl.post(f"/api/drafts/{d['draft_id']}/confirm").status_code == 200
        assert cl.get('/api/queue').status_code == 200
        assert cl.post('/api/drafts', data={}).status_code == 400


def test_reference_lists_and_suggestion_categories(service):
    cats = {c['id']: c for c in service.categories()}
    assert cats['water_supply']['offices'][0] == 'jalkal_lko'
    assert {'jjm_lko', 'gp_rural'} <= set(cats['water_supply']['offices'])
    offices = {o['office_id']: o for o in service.offices()}
    assert offices['mvvnl_lko']['short_en'] == 'MVVNL' and all(o['short_en'] for o in offices.values())
    d = service.create_draft('Paani aur bijli dono do din se nahi aa rahe Aliganj mein')
    top3 = d['complaint']['issues'][0]['route']['top3']
    assert top3[0]['category'] == d['complaint']['issues'][0]['extraction']['category']


def test_officer_name_can_be_hindi(tmp_settings, monkeypatch):
    from urllib.parse import quote

    from fastapi.testclient import TestClient

    from arzi import api
    monkeypatch.setattr(api, 'settings', tmp_settings)
    with TestClient(api.app) as cl:
        cl.post('/api/admin/seed-demo')
        iss = cl.get('/api/queue').json()['issues'][0]['id']
        name = 'नोडल अधिकारी'
        r = cl.post(f'/api/issues/{iss}/update', json={'text': 'Team assigned', 'status': 'assigned'},
                    headers={'X-Arzi-Officer': quote(name)})
        assert r.status_code == 200
        assert cl.get('/api/audit?n=1').json()['entries'][0]['actor'] == name

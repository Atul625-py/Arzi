"""The danger question in the citizen flow, officers clearing an emergency, and fair queue ordering
(v0.5, built at the hackathon on 8 Dec 2026)."""
import pytest

from arzi.service import Conflict

RISK = 'Aliganj mein deewar kabhi bhi gir sakti hai, bachche paas mein khelte hain'


# ---------------------------------------------------------------- the danger question in a draft
def test_risk_asks_the_danger_question_and_yes_files_an_emergency(service):
    d = service.create_draft(RISK)
    q = d['question']
    assert d['lane'] != 'emergency' and q['id'] == 'danger_now' and q['skippable']
    assert [o['id'] for o in q['options']] == ['yes', 'no'] and 'gir sakti' in q['why_en']
    d2 = service.answer_question(d['draft_id'], 'danger_now', 'yes')
    assert d2['lane'] == 'emergency' and d2['ticket_no'] and d2['question'] is None
    assert d2['emergency']['contacts'][0]['number'] == '112'


def test_no_keeps_it_urgent_and_does_not_ask_again(service):
    d = service.create_draft(RISK)
    d2 = service.answer_question(d['draft_id'], 'danger_now', 'no')
    assert d2['lane'] != 'emergency' and d2['priority'] == 'P1' and d2['question'] is None
    assert d2['answers'] == {'danger_now': 'no'}
    ack = service.confirm_draft(d2['draft_id'])
    assert ack['ticket_no'] and ack['items'][0]['priority'] == 'P1'


def test_skip_is_allowed_and_unknown_answers_are_refused(service):
    d = service.create_draft(RISK)
    assert service.answer_question(d['draft_id'], 'danger_now', 'skip')['question'] is None
    with pytest.raises(ValueError):
        service.answer_question(d['draft_id'], 'danger_now', 'maybe')


def test_an_emergency_is_never_held_back_by_a_question(service):
    d = service.create_draft('Gomti Nagar mein aag lag gayi hai, jaldi aao')
    assert d['lane'] == 'emergency' and d['ticket_no'] and d['question'] is None


def test_answers_keep_the_gps_place(service):
    d = service.create_draft('Deewar kabhi bhi gir sakti hai', lat=26.8601, lon=81.0031)
    d2 = service.answer_question(d['draft_id'], 'danger_now', 'no')
    assert d2['readback']['items'][0]['place_en'].startswith('Vinay Khand')


# ---------------------------------------------------------------- an officer clears an emergency
def _file(service, text):
    d = service.create_draft(text)
    return service.confirm_draft(d['draft_id'])['items'][0]


def test_clearing_needs_a_reason_and_keeps_a_department_emergency_urgent(service):
    item = _file(service, 'Sadak par bijli ka taar gira hai Charbagh mein')
    assert item['status'] == 'emergency'
    with pytest.raises(ValueError):
        service.clear_emergency(item['issue_id'], 'Officer A', 'no')
    out = service.clear_emergency(item['issue_id'], 'Officer A', 'Lineman checked: the wire is an old dead cable')
    assert out['status'] == 'open' and out['priority'] == 'P1' and out['sent_to_review'] == 0
    row = next(i for i in service.queue()['issues'] if i['id'] == item['issue_id'])
    assert not row['emergency'] and row['emergency_cleared']['by'] == 'Officer A'
    log = service.audit_tail(5)
    assert log['chain_ok'] and log['entries'][0]['action'] == 'emergency_cleared'
    assert 'old dead cable' in log['entries'][0]['details']['reason']
    with pytest.raises(Conflict):
        service.clear_emergency(item['issue_id'], 'Officer A', 'Lineman checked: the wire is an old dead cable')


def test_clearing_an_emergency_with_no_department_sends_it_to_review(service):
    item = _file(service, 'Gomti Nagar mein aag lag gayi hai, jaldi aao')
    out = service.clear_emergency(item['issue_id'], 'Officer B', 'Called back: it was a garbage fire, already out')
    assert out['status'] == 'cleared' and out['sent_to_review'] == 1
    assert item['issue_id'] not in [i['id'] for i in service.queue()['issues']]
    review = service.review_queue()
    assert review and review[0]['priority'] == 'P1' and review[0]['category'] is None
    # the citizen's timeline never shows the officer's private reason
    track = service.track(item['issue_id'] and review[0]['ticket_no'], service.track_key(review[0]['ticket_no']))
    assert all('garbage fire' not in e['en'] for e in track['events'])


# ---------------------------------------------------------------- fair ordering
def test_volume_never_buries_a_single_report_that_is_as_urgent(service):
    for t in ['Aliganj mein sadak par bade gaddhe hain', 'Aliganj ki sadak mein gaddhe ho gaye hain',
              'Aliganj mein sadak toot gayi hai, gaddhe hain', 'Aliganj sadak gaddhe bahut hain',
              'Aliganj mein sadak par gaddhe, bahut pareshani hai']:
        _file(service, t)
    single = _file(service, 'Rasulpur gaon mein chaar din se paani nahi aa raha, buzurg pareshan hain')
    rows = service.queue()['issues']
    big = next(r for r in rows if r['member_count'] >= 5)
    assert big['priority'] == 'P1' and big['own_priority'] == 'P2' and big['raised_by_reports']
    ids = [r['id'] for r in rows]
    assert ids.index(single['issue_id']) < ids.index(big['id'])

"""Decision-aware questions (v0.5, built at the hackathon on 8 Dec 2026).

Before asking, Arzi runs every possible answer through its own rules and asks only if an answer would change the
office, the priority or the lane, at most two questions, never in an emergency, always skippable."""
import pytest

ROAD = 'Aliganj mein sadak toot gayi hai, bade gaddhe hain'
WATER = 'Gomti Nagar mein paani nahi aa raha'


def test_a_road_complaint_asks_the_kind_of_road_because_it_decides_the_office(service):
    d = service.create_draft(ROAD)
    q = d['question']
    assert q['id'] == 'road_type' and [o['id'] for o in q['options']] == ['lane', 'main_road', 'national_highway', 'state_highway', 'highway']
    offices = {e['option']: e['office'] for e in q['effects']}
    assert offices['lane'] == 'nn_lko_engineering' and offices['highway'] == 'nhai_lko'
    assert 'decides the office' in q['why_en'] and 'NHAI' in q['why_en'] and 'विभाग' in q['why_hi']


def test_a_rural_road_offers_village_road_instead_of_main_road(service):
    q = service.create_draft('Rasulpur gaon mein sadak kharab hai')['question']
    opts = {e['option']: e['office'] for e in q['effects']}
    assert set(opts) == {'lane', 'village_road', 'national_highway', 'state_highway', 'highway'}
    assert opts['lane'] == 'gp_rural' and opts['village_road'] == 'pwd_lko'


def test_the_answer_is_applied_explained_and_kept(service):
    d = service.create_draft(ROAD)
    d2 = service.answer_question(d['draft_id'], 'road_type', 'highway')
    p = d2['complaint']['issues'][0]
    assert p['extraction']['road_type'] == 'highway' and p['route']['rule']['id'] == 'ROAD-HIGHWAY'
    assert d2['lane'] == 'review'                                   # a highway of unknown kind: a person checks
    a = d2['asked'][0]
    assert a['answer_en'].startswith('A highway') and 'NHAI' in a['why_en']
    ack = service.confirm_draft(d2['draft_id'])
    assert ack['items'][0]['status'] == 'needs_review'
    review = service.review_queue()[0]
    assert review['rule']['id'] == 'ROAD-HIGHWAY' and review['asked'][0]['question'] == 'road_type'


def test_a_question_that_changes_only_priority_is_asked_and_says_so(service):
    q = service.create_draft(WATER)['question']
    assert q['id'] == 'scope'
    pr = {e['option']: e['priority'] for e in q['effects']}
    assert pr == {'house': 'P2', 'lane': 'P1', 'area': 'P1'} and 'how soon' in q['why_en']
    d = service.create_draft(WATER)
    d2 = service.answer_question(d['draft_id'], 'scope', 'area')
    assert d2['priority'] == 'P1' and d2['complaint']['issues'][0]['extraction']['scale'] == 'neighbourhood'


def test_nothing_is_asked_when_no_answer_would_change_anything(service):
    d = service.create_draft('Gomti Nagar mein chaar din se paani nahi aa raha, kai gharon mein')
    assert d['priority'] == 'P1' and d['question'] is None


def test_never_more_than_two_questions(service):
    d = service.create_draft(ROAD)
    d = service.answer_question(d['draft_id'], 'road_type', 'lane')
    assert d['question'] and d['question']['id'] == 'since'
    d = service.answer_question(d['draft_id'], 'since', 'skip')
    assert d['question'] is None and len(d['answers']) == 2


def test_no_decision_question_while_the_place_is_missing(service):
    d = service.create_draft('Sadak toot gayi hai, bade gaddhe hain')
    assert d['lane'] == 'clarify' and d['followup']['field'] == 'place' and d['question'] is None


def test_a_personal_case_is_not_asked_about_vulnerable_people(service):
    d = service.create_draft('Meri vidhwa pension 6 mahine se nahi aayi, Aliganj')
    assert d['question'] is None


def test_questions_about_a_second_problem_are_keyed_to_it(service):
    text = ('Gomti Nagar mein chaar din se paani nahi aa raha, kai gharon mein. '
            'Aliganj mein sadak toot gayi hai, gaddhe hain.')
    d = service.create_draft(text)
    assert d['question']['id'] == 'road_type@1' and d['question']['problem'] == 1
    d2 = service.answer_question(d['draft_id'], 'road_type@1', 'lane')
    issues = d2['complaint']['issues']
    assert issues[1]['extraction']['road_type'] == 'lane' and issues[1]['route']['rule']['id'] == 'ROAD-CITY-LANE'


def test_unknown_question_keys_are_refused(service):
    d = service.create_draft(ROAD)
    for key, ans in [('road_type', 'expressway'), ('colour', 'red')]:
        with pytest.raises(ValueError):
            service.answer_question(d['draft_id'], key, ans)

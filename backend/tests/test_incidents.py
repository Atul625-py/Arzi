"""Incident links across departments (v0.5, built at the hackathon on 8 Dec 2026).

Two different problems that are commonly connected, open in the same area in the same days (a power cut and no
water in Mahanagar), are SUGGESTED as one incident. An officer confirms or rejects; issues are never merged, no
office changes, no cause is claimed, and a rejected suggestion is not made again."""
from datetime import timedelta

import pytest

from arzi.service import Conflict
from arzi.store import Incident, Issue, now

POWER = 'Mahanagar mein kal raat se bijli nahi hai, poore mohalle mein andhera hai'
WATER = 'महानगर में सुबह से पानी नहीं आया, मोटर नहीं चल रही'


def _file(service, text, at=None):
    d = service.create_draft(text, at=at)
    return service.confirm_draft(d['draft_id'], at=at)['items'][0]


def test_a_power_cut_and_no_water_in_one_area_are_suggested_as_one_incident(service):
    a, b = _file(service, POWER), _file(service, WATER)
    rows = service.incidents()['incidents']
    assert len(rows) == 1
    inc = rows[0]
    assert inc['link_id'] == 'POWER-WATER' and inc['status'] == 'suggested'
    assert {i['id'] for i in inc['issues']} == {a['issue_id'], b['issue_id']}
    assert 'Both in Mahanagar' in inc['evidence'] and 'Two offices: MVVNL and Jal Kal Vibhag' in inc['evidence']
    assert 'pumps' in inc['why_en'] and 'not a finding' in inc['basis']
    assert a['issue_id'] != b['issue_id']                                  # never merged
    row = next(r for r in service.queue()['issues'] if r['id'] == a['issue_id'])
    assert row['incident']['id'] == inc['id'] and service.queue()['incidents_suggested'] == 1
    assert service.issue_detail(b['issue_id'])['incidents'][0]['id'] == inc['id']


def test_no_suggestion_when_the_places_are_far_apart_or_the_problems_unrelated(service):
    _file(service, 'Telibagh mein kal raat se bijli nahi hai')
    _file(service, 'Jankipuram mein subah se paani nahi aa raha')
    _file(service, 'Mahanagar mein street light kharab hai')
    _file(service, 'Mahanagar mein sadak toot gayi hai, gali ki sadak')
    assert service.incidents()['incidents'] == []


def test_no_suggestion_when_the_reports_are_weeks_apart(service):
    _file(service, POWER, at=now() - timedelta(days=12))
    _file(service, WATER)
    assert service.incidents()['incidents'] == []


def test_confirming_and_rejecting_need_a_person_and_are_logged(service):
    _file(service, POWER), _file(service, WATER)
    inc = service.incidents()['incidents'][0]
    with pytest.raises(ValueError):
        service.decide_incident(inc['id'], 'Officer A', 'reject', '')
    out = service.decide_incident(inc['id'], 'Officer A', 'confirm', 'Substation fault confirmed by MVVNL')
    assert out['status'] == 'confirmed' and out['decided_by'] == 'Officer A'
    with pytest.raises(Conflict):
        service.decide_incident(inc['id'], 'Officer A', 'reject', 'changed my mind')
    log = service.audit_tail(5)
    assert log['chain_ok'] and log['entries'][0]['action'] == 'incident_confirmed'


def test_a_rejected_suggestion_is_not_made_again(service):
    a, _b = _file(service, POWER), _file(service, WATER)
    inc = service.incidents()['incidents'][0]
    service.decide_incident(inc['id'], 'Officer A', 'reject', 'Separate faults: the pump was repaired')
    _file(service, 'Mahanagar mein bijli gayab hai, raat se')               # joins the power issue
    assert service.incidents()['incidents'] == []
    assert service.incidents('rejected')['incidents'][0]['reason'].startswith('Separate faults')
    with service.Session() as db:
        assert db.query(Issue).filter(Issue.id == a['issue_id']).one().member_count == 2


def test_a_third_related_issue_joins_the_suggestion(service):
    _file(service, POWER), _file(service, WATER)
    _file(service, 'Mahanagar mein street light nahi jal rahi, andhera rehta hai')
    inc = service.incidents()['incidents']
    assert {i['link_id'] for i in inc} == {'POWER-WATER', 'POWER-STREETLIGHT'}


def test_several_peoples_pension_cases_at_one_office_suggest_a_backlog(service):
    for text in ['Meri vridha pension teen mahine se nahi aayi, Telibagh',
                 'Mere pita ji ki budhapa pension band ho gayi hai, Aashiana']:
        _file(service, text)
    assert service.incidents()['incidents'] == []                           # two is not a pattern
    _file(service, 'मेरी वृद्धावस्था पेंशन चार महीने से नहीं मिली, आलमबाग')
    inc = service.incidents()['incidents'][0]
    assert inc['kind'] == 'backlog' and len(inc['issues']) == 3
    assert inc['evidence'][0].startswith("3 people's own cases at Social Welfare")
    _file(service, 'Meri vridha pension do mahine se ruki hai, Aminabad')
    inc = service.incidents()['incidents'][0]
    assert len(inc['issues']) == 4 and inc['evidence'][0].startswith("4 people's")
    with service.Session() as db:
        assert db.query(Incident).count() == 1

"""Personal cases are never merged (v0.5, built at the hackathon on 8 Dec 2026).

Two people whose pensions are late are not reporting the same problem. A person's own case gets an issue of its
own, unless the words say many people are affected (a pension camp not held), and nothing joins it."""


def _issue(service, text):
    d = service.create_draft(text)
    return service.confirm_draft(d['draft_id'])['items'][0]['issue_id']


def test_two_peoples_pensions_stay_two_issues(service):
    a = _issue(service, 'Aliganj mein meri vidhwa pension chhah mahine se nahi aayi')
    b = _issue(service, 'Aliganj mein meri vidhwa pension teen mahine se band hai')
    assert a and b and a != b
    detail = service.issue_detail(a)
    assert detail['personal_case'] and detail['member_count'] == 1


def test_a_shared_pension_problem_still_merges(service):
    a = _issue(service, 'Gosainganj mein viklang pension ka camp kab lagega, sabhi log pareshan hain')
    b = _issue(service, 'Gosainganj mein divyang pension camp nahi laga, kai log intezaar kar rahe hain')
    assert a == b
    assert not service.issue_detail(a)['personal_case']


def test_nothing_joins_a_personal_case(service):
    a = _issue(service, 'Gosainganj mein meri viklang pension band ho gayi hai')
    b = _issue(service, 'Gosainganj mein viklang pension ka camp nahi laga, sabhi log pareshan')
    assert a != b


def test_evidence_for_officers_comes_with_each_complaint(service):
    iid = _issue(service, 'Gomti Nagar mein chaar din se paani nahi aa raha, buzurg pareshan hain')
    m = service.issue_detail(iid)['members'][0]
    fields = {e['field'] for e in m['extraction']['evidence']}
    assert {'category', 'duration', 'vulnerable'} <= fields
    assert m['rule']['id'] == 'WATER-CITY' and m['problem_en']
    assert service.issue_detail(iid)['rule']['id'] == 'WATER-CITY'

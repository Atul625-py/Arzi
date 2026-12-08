"""Priority that rises when an issue is left unsolved (v0.6, built at the hackathon on the night of 8-9 Dec 2026).

An issue past its time limit goes up one level, and past twice the limit one more, but never above P1: P0 stays
for danger to life. The issue's own priority still breaks ties, so an issue raised only by age never goes ahead of
one that is as urgent on its own. Worked out when read, so there is no background job to fail."""
from datetime import timedelta

from arzi.insights import aged_priority
from arzi.store import Issue, now


def test_one_level_past_the_limit_two_past_twice_never_above_p1():
    t = now()
    due = t - timedelta(days=1)
    assert aged_priority('P3', t + timedelta(hours=1), 15, t) == ('P3', 0, 0.0)          # not yet due
    assert aged_priority('P3', due, 15, t)[:2] == ('P2', 1)                                 # past the limit
    assert aged_priority('P3', t - timedelta(days=16), 15, t)[:2] == ('P1', 2)             # past twice the limit
    assert aged_priority('P2', t - timedelta(days=40), 15, t)[:2] == ('P1', 1)             # capped at P1
    assert aged_priority('P1', t - timedelta(days=40), 15, t)[:2] == ('P1', 0)
    assert aged_priority('P0', t - timedelta(days=40), 15, t)[:2] == ('P0', 0)
    assert aged_priority('P3', due, 15, t, active=False)[:2] == ('P3', 0)                 # resolved: no raise


def file(service, text):
    d = service.create_draft(text, synthetic=True)
    return service.confirm_draft(d['draft_id'])['items'][0]['issue_id']


def test_an_overdue_issue_rises_in_the_queue_with_its_reason_but_not_past_one_urgent_on_its_own(service):
    old = file(service, 'Aashiana mein hamari gali ki street light kharab hai, theek karwa dijiye')     # P2
    urgent = file(service, 'Gomti Nagar mein chaar din se paani nahi aa raha, buzurg log pareshan hain')  # P1 on its own
    with service.Session() as db:
        iss = db.get(Issue, old)
        iss.created_at, iss.sla_due = now() - timedelta(days=17), now() - timedelta(days=2)
        db.commit()
    rows = {r['id']: r for r in service.queue()['issues']}
    assert rows[urgent]['priority'] == 'P1' and rows[urgent]['raised_by_age'] == 0
    r = rows[old]
    assert (r['priority'], r['priority_before_age'], r['raised_by_age']) == ('P1', 'P2', 1)
    assert 'past its 15-day time limit' in r['age_reason']
    order = [x['id'] for x in service.queue()['issues']]
    assert order.index(urgent) < order.index(old)                     # urgent on its own goes first
    overdue = [a for a in service.alerts()['alerts'] if a['issue_id'] == old and a['kind'] == 'overdue']
    assert overdue and 'priority raised from P2 to P1' in overdue[0]['text']
    assert 'never above P1' in service.queue()['order_rule']


def test_a_resolved_issue_is_not_raised(service):
    old = file(service, 'Aashiana mein hamari gali ki street light kharab hai, theek karwa dijiye')
    service.post_update(old, 'Asha', 'Fitting replaced', 'resolved')
    with service.Session() as db:
        iss = db.get(Issue, old)
        iss.sla_due = now() - timedelta(days=20)
        db.commit()
    d = service.issue_detail(old)
    assert d['priority'] == d['priority_before_age'] and d['raised_by_age'] == 0

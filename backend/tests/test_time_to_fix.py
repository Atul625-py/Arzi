"""Time to fix from similar past cases (v0.6, built at the hackathon on the night of 8-9 Dec 2026).

How long similar issues took at the same office, for the same problem (widening to the kind of problem, then the
office, when fewer than 5 were resolved), over 90 days. Issues still open count as not fixed yet (Kaplan-Meier), so
the slow ones are not dropped and the estimate is not too rosy. It is a range beside the official time limit."""
from datetime import timedelta

from arzi.insights import km_quantiles
from arzi.store import Issue, now


def test_kaplan_meier_counts_open_issues_so_the_estimate_is_not_too_rosy():
    assert km_quantiles([(10, True), (20, True), (30, True), (40, True)]) == \
        {'q25': 10, 'q50': 20, 'q75': 30, 'cases': 4, 'resolved': 4}
    km = km_quantiles([(10, True), (20, False), (30, True), (40, False)])
    assert (km['q25'], km['q50'], km['q75']) == (10, 30, None)       # resolved-only median would say 20
    assert km_quantiles([(5, False), (9, False)]) is None              # nothing resolved: no estimate


def test_an_issue_shows_how_long_similar_issues_took_beside_its_time_limit(tmp_settings):
    from arzi.service import ArziService
    tmp_settings.demo_history = True
    svc = ArziService(tmp_settings)
    assert svc.seed_demo()['history'] == 30
    water = next(i for i in svc.queue()['issues'] if i['label'] == 'Water outage')
    eta = svc.issue_detail(water['id'])['eta']
    assert eta['basis'] == 'same problem' and eta['resolved'] >= 5 and eta['cases'] > eta['resolved']
    assert eta['low_hours'] <= eta['typical_hours'] <= eta['high_hours'] and eta['time_limit_days'] == 15
    assert eta['synthetic'] is True and eta['window_days'] == 90


def test_too_few_resolved_cases_give_no_estimate(service):
    d = service.create_draft('Aashiana mein hamari gali ki street light kharab hai, theek karwa dijiye', synthetic=True)
    iid = service.confirm_draft(d['draft_id'])['items'][0]['issue_id']
    eta = service.issue_detail(iid)['eta']
    assert eta['basis'] is None and eta['typical_hours'] is None and eta['time_limit_days'] == 15


def test_likely_to_miss_its_limit_is_an_alert(tmp_settings):
    from arzi.service import ArziService
    tmp_settings.demo_history = True
    svc = ArziService(tmp_settings)
    svc.seed_demo()
    water = next(i for i in svc.queue()['issues'] if i['label'] == 'Water outage')
    with svc.Session() as db:          # a short time left: similar issues at Jal Kal take about two days
        iss = db.get(Issue, water['id'])
        iss.created_at, iss.sla_due = now() - timedelta(hours=1), now() + timedelta(hours=3)
        db.commit()
    late = [a for a in svc.alerts()['alerts'] if a['issue_id'] == water['id'] and a['kind'] == 'likely_late']
    assert late and 'similar issues at Jal Kal Vibhag usually take' in late[0]['text']


def test_the_demo_history_goes_only_into_an_empty_database(tmp_settings):
    """Filed later, a synthetic water outage in Gomti Nagar would join the open one and then close it."""
    from arzi.service import ArziService
    tmp_settings.demo_history = True
    svc = ArziService(tmp_settings)
    assert svc.seed_demo()['history'] == 30
    open_before = {i['id'] for i in svc.queue()['issues']}
    assert svc.seed_demo()['history'] == 0                      # a second seed adds no history
    assert open_before <= {i['id'] for i in svc.queue()['issues']}   # and closes nothing

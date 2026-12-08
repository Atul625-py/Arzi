"""Every emergency must be something an officer can open: an issue in the queue, even when no department
category covers it (fire, missing child) or the citizen gave no place. Found on 7 Dec 2026: such reports
only showed a banner that would not open, labelled "place unknown" and "problem not clear"."""
from arzi.service import DUTY_OFFICE, EMERGENCY_CAT
from arzi.store import Item

FIRE = 'Gomti Nagar mein aag lag gayi hai, jaldi aao'


def _file(service, text):
    d = service.create_draft(text)
    return d, service.confirm_draft(d['draft_id'])


def test_fire_is_named_and_filed_as_an_openable_issue(service):
    d, ack = _file(service, FIRE)
    rb = d['readback']['items'][0]
    assert d['lane'] == 'emergency' and rb['problem_en'] == 'Fire' and rb['problem_hi'] == 'आग'
    assert rb['office_en'].startswith('Duty officer') and 'आग' in d['readback']['speak_hi']
    item = ack['items'][0]
    assert item['status'] == 'emergency' and item['issue_id'] and item['office']['office_id'] == DUTY_OFFICE
    q = service.queue()
    assert q['emergencies_without_place'] == []
    row = next(i for i in q['issues'] if i['id'] == item['issue_id'])
    assert row['emergency'] and row['priority'] == 'P0' and row['label'] == 'Fire' and row['category_label'] == 'Emergency'
    assert q['issues'][0]['priority'] == 'P0'                                   # safety first in the queue
    assert [c['number'] for c in row['emergency_contacts']] == ['112', '101']   # what the citizen was told to call
    detail = service.issue_detail(item['issue_id'])
    assert detail['members'] and detail['office']['office_id'] == DUTY_OFFICE
    chips = service.preview(FIRE)['issues'][0]
    assert chips['problem_en'] == 'Fire' and chips['lane'] == 'emergency'


def test_same_fire_joins_one_issue_but_other_emergencies_stay_apart(service):
    _, a = _file(service, FIRE)
    _, b = _file(service, 'Gomti Nagar mein bahut tez aag lagi hai, dhuan hi dhuan')
    _, c = _file(service, 'Gomti Nagar mein mera bachcha kho gaya hai')
    assert a['items'][0]['issue_id'] == b['items'][0]['issue_id']
    assert c['items'][0]['issue_id'] not in (None, a['items'][0]['issue_id'])
    row = next(i for i in service.queue()['issues'] if i['id'] == c['items'][0]['issue_id'])
    assert row['label'] == 'Missing child'


def test_emergency_without_a_place_still_gets_its_own_issue(service):
    _, a = _file(service, 'aag lag gayi hai jaldi aao')
    _, b = _file(service, 'aag lag gayi hai jaldi aao')
    ia, ib = a['items'][0]['issue_id'], b['items'][0]['issue_id']
    assert ia and ib and ia != ib                       # no place: never merged
    assert service.issue_detail(ia)['members']


def test_department_emergencies_keep_their_department(service):
    _, ack = _file(service, 'Charbagh ke paas sadak par bijli ka taar gira hua hai')
    item = ack['items'][0]
    assert item['issue_id'] and item['office']['office_id'] == 'mvvnl_lko'


def test_old_orphan_emergencies_are_linked_at_start(service, tmp_settings):
    """Databases made before v0.4.2 hold emergencies with no issue; a restart links them."""
    from arzi.service import ArziService
    _, ack = _file(service, FIRE)
    with service.Session() as db:          # undo the link, as an older version would have left it
        it = db.get(Item, ack['items'][0]['item_id'])
        it.issue_id, it.category, it.subcategory, it.summary_en = None, None, None, 'Problem not clear in Gomti Nagar'
        db.commit()
    again = ArziService(tmp_settings)
    with again.Session() as db:
        it = db.get(Item, ack['items'][0]['item_id'])
        assert it.issue_id and it.category == EMERGENCY_CAT and it.subcategory == 'fire'
        assert it.summary_en == 'Fire in Gomti Nagar'
    assert again.queue()['emergencies_without_place'] == []

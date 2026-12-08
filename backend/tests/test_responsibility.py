"""Responsibility rules (v0.5, built at the hackathon on 8 Dec 2026).

The kind of road decides who owns it: a city lane is the Nagar Nigam's, a road between villages PWD's, a national
highway NHAI's. Every decision carries the rule's id, its reason, what it rests on and whether that is a public
source. The AI reads facts; the rules choose the office."""
import pytest
import yaml

from arzi.config import DATA_DIR
from arzi.extract import ground
from arzi.lexicon import get_lexicon
from arzi.places import get_gazetteer
from arzi.routing import get_router
from arzi.rules_extract import extract_rules
from arzi.schemas import Evidence

LEX, GAZ, ROUTER = get_lexicon(), get_gazetteer(), get_router()
AGREE = lambda cat: {'top': cat, 'shares': {cat: 0.9}}  # noqa: E731


def decide(text):
    ix = extract_rules(text, LEX).issues[0]
    place, _ = GAZ.resolve(text)
    return ix, ROUTER.decide(ix, place, AGREE(ix.category), 0.5, {})


def test_every_rule_has_an_id_a_reason_and_what_it_rests_on():
    rows = yaml.safe_load((DATA_DIR / 'routing.yaml').read_text(encoding='utf-8'))['rows']
    assert len({r['id'] for r in rows}) == len(rows)
    for r in rows:
        assert r['why'] and r.get('basis'), r['id']
        assert isinstance(r.get('verified'), bool), r['id']
        if not r['verified']:
            assert r.get('note') or 'road' in r['id'].lower() or r['id'] == 'SCHOLARSHIP', f"{r['id']}: say what is unconfirmed"


@pytest.mark.parametrize('text, road_type, rule, office, auto', [
    ('Aliganj ki gali mein sadak toot gayi hai', 'lane', 'ROAD-CITY-LANE', 'nn_lko_engineering', True),
    ('Alambagh ki main road par bade gaddhe hain', 'main_road', 'ROAD-CITY-MAIN', 'nn_lko_engineering', True),
    ('Kisan Path par Aliganj ke paas bade gaddhe hain', 'national_highway', 'ROAD-NATIONAL-HIGHWAY', 'nhai_lko', True),
    ('NH 27 par Alambagh ke paas sadak toot gayi hai', 'national_highway', 'ROAD-NATIONAL-HIGHWAY', 'nhai_lko', True),
    ('State highway par Malihabad ke paas gaddhe hain', 'state_highway', 'ROAD-STATE-HIGHWAY', 'pwd_lko', True),
    ('चिनहट ब्लॉक के गाँव की सड़क पर गड्ढे हैं', 'village_road', 'ROAD-VILLAGE-LINK', 'pwd_lko', True),
    ('Rasulpur gaon ki gali mein kharanja toot gaya hai', 'lane', 'ROAD-VILLAGE-LANE', 'gp_rural', True),
])
def test_the_kind_of_road_decides_the_office(text, road_type, rule, office, auto):
    ix, d = decide(text)
    assert ix.road_type == road_type and d.rule['id'] == rule
    assert (d.chosen.office_id if d.chosen else d.top3[0].office_id) == office and d.auto == auto


def test_a_highway_of_unknown_kind_goes_to_a_person_with_nhai_first():
    ix, d = decide('Aliganj ke paas highway par bade gaddhe hain')
    assert ix.road_type == 'highway' and d.rule['id'] == 'ROAD-HIGHWAY' and d.rule['review']
    assert not d.auto and d.top3[0].office_id == 'nhai_lko' and 'needs a person to confirm' in d.reason


def test_unknown_road_type_is_reported_as_missing():
    ix, d = decide('Aliganj mein sadak toot gayi hai')
    assert ix.road_type is None and d.rule['id'] == 'ROAD-CITY' and d.rule['depends_on'] == ['road_type']
    assert d.chosen.office_id == 'nn_lko_engineering'


def test_decisions_carry_the_rule_and_its_source():
    _, d = decide('Gomti Nagar mein chaar din se paani nahi aa raha')
    assert d.rule['id'] == 'WATER-CITY' and d.rule['verified'] and 'Jal Kal' in d.rule['basis']
    _, d = decide('Aliganj mein machhar bahut hain, fogging nahi hui')
    assert d.rule['id'] == 'HEALTH-MOSQUITO' and not d.rule['verified'] and d.rule['note']


def test_nhai_office_is_sourced_and_has_the_national_helpline():
    o = ROUTER.offices['nhai_lko']
    assert o['verified'] and o['helpline'] == '1033' and 'Vikrant Khand' in o['source'] and o['note']


def test_the_ai_cannot_claim_a_kind_of_road_the_complaint_does_not_say():
    text = 'Aliganj mein sadak toot gayi hai'
    x = extract_rules(text, LEX)
    x.issues[0].road_type = 'national_highway'                     # no supporting words
    x, notes = ground(x, text, GAZ)
    assert x.issues[0].road_type is None and any('kind of road' in n for n in notes)
    x = extract_rules('Aliganj ke paas NH 27 par gaddhe', LEX)
    x.issues[0].evidence.append(Evidence(field='road_type', quote='NH 27'))
    x, _ = ground(x, 'Aliganj ke paas NH 27 par gaddhe', GAZ)
    assert x.issues[0].road_type == 'national_highway'


def test_same_kind_of_problem_with_different_owners_is_not_grouped(service):
    svc = service
    """Found with the v0.5 challenge set: an NH 27 pothole near Alambagh joined a city-road pothole issue in
    Alambagh. They have different owners (NHAI and the Nagar Nigam), so they must stay two issues."""
    def file(text):
        d = svc.create_draft(text, synthetic=True)
        ack = svc.confirm_draft(d['draft_id'], insist=True) if not d.get('ticket_no') else svc.confirm_draft(d['draft_id'])
        return ack['items'][0]
    city = file('Alambagh mein sadak par bada gaddha hai')
    nh = file('NH 27 par Alambagh ke paas bade gaddhe hain')
    assert city['office']['office_id'] == 'nn_lko_engineering' and nh['office']['office_id'] == 'nhai_lko'
    assert city['issue_id'] and nh['issue_id'] and city['issue_id'] != nh['issue_id']
    again = file('Alambagh mein sadak par gaddhe ho gaye hain')
    assert again['issue_id'] == city['issue_id']       # the same city-road problem still groups

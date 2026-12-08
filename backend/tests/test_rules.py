import pytest

from arzi.lexicon import get_lexicon
from arzi.places import get_gazetteer
from arzi.routing import get_router
from arzi.rules_extract import extract_rules
from arzi.schemas import PlaceMatch
from arzi.text import tokenize
from arzi.triage import triage_issue

LEX = get_lexicon()
GAZ = get_gazetteer()


def run_triage(text):
    x = extract_rules(text, LEX)
    place, _ = GAZ.resolve(text)
    cats = [i.category for i in x.issues]
    return x, [triage_issue(tokenize(text), i, n, cats, x.case_type, place, LEX, 0.75, text=text) for n, i in enumerate(x.issues)]


@pytest.mark.parametrize('text', ['Sadak par bijli ka taar gira hai Charbagh mein',
                                  'सड़क पर बिजली का तार गिरा है, आलमबाग',
                                  'A live wire is lying on the road in Aliganj'])
def test_live_wire_is_p0_in_three_languages(text):
    _, tri = run_triage(text)
    assert tri[0].priority == 'P0' and tri[0].lane == 'emergency'
    assert '1912' in tri[0].contacts and tri[0].needs_confirmation


def test_missing_child_contacts():
    _, tri = run_triage('Aliganj mein mera bachcha laapata hai')
    assert tri[0].priority == 'P0' and '1098' in tri[0].contacts


def test_llm_cannot_go_above_p1_without_a_rule():
    x, tri = run_triage('Gomti Nagar mein chaar din se paani nahi aa raha, kai gharon mein, buzurg pareshan hain')
    assert tri[0].priority == 'P1' and tri[0].rule_priority is None
    assert any('elderly' in r for r in tri[0].reasons)


def test_hazard_sets_p1_floor():
    _, tri = run_triage('Aminabad mein khula manhole hai, sewer ka dhakkan nahi hai')
    assert tri[0].priority == 'P1' and tri[0].rule_priority == 'P1'


def test_redirect_is_only_a_suggestion():
    _, tri = run_triage('Mujhe RTI se jaankari chahiye ki sadak ka budget kitna tha')
    assert tri[0].lane == 'redirect' and tri[0].redirect['type'] == 'rti'


def test_missing_place_asks_one_question():
    _, tri = run_triage('Teen din se paani nahi aa raha')
    assert tri[0].lane == 'clarify' and tri[0].followup['field'] == 'place'


def test_letter_with_two_problems_is_split():
    x, _ = run_triage('विनय खण्ड गोमती नगर में चार दिन से पानी नहीं आ रहा है। गली की स्ट्रीट लाइट भी ख़राब है।')
    assert [i.category for i in x.issues] == ['water_supply', 'street_lighting']


def test_place_named_as_location_is_not_a_second_problem():
    x, _ = run_triage('Sadak par bijli ka taar gira hai')
    assert [i.category for i in x.issues] == ['electricity']


def test_places_both_scripts_and_specificity():
    for t in ['गोमती नगर में पानी नहीं', 'gomtinagar mein paani nahi', 'Gomti Nagar mein']:
        m, _ = GAZ.search(t)
        assert m.name == 'Gomti Nagar' and m.area_type == 'urban'
    m, _ = GAZ.search('विनय खण्ड गोमती नगर में')
    assert m.name == 'Vinay Khand, Gomti Nagar'
    m, _ = GAZ.search('ग्राम रसूलपुर में नाली बंद')
    assert m.area_type == 'rural'


def test_gps_nearest_place():
    m = GAZ.nearest(26.8601, 81.0031)
    assert m.name.startswith('Vinay Khand')


def test_routing_table_specificity_and_jurisdiction():
    r = get_router()
    assert r.lookup('water_supply', 'outage', 'urban')[0][0] == 'jalkal_lko'
    assert r.lookup('water_supply', 'outage', 'rural')[0][0] == 'jjm_lko'
    assert r.lookup('water_supply', 'handpump', 'rural')[0][0] == 'gp_rural'
    assert r.lookup('drainage_sewer', 'sewer_overflow', 'urban')[0][0] == 'jalkal_lko'
    assert r.lookup('drainage_sewer', 'drain_blocked', 'urban')[0][0] == 'nn_lko_engineering'


def test_routing_is_decided_by_named_checks_and_knn_no_longer_blocks():
    """v0.5 adaptive routing: the decision is a list of checks; similar past complaints (kNN) cannot block a route."""
    r = get_router()
    x = extract_rules('Gomti Nagar mein paani nahi aa raha', LEX).issues[0]
    place, _ = GAZ.resolve('Gomti Nagar mein paani nahi aa raha')
    agree = {'top': 'water_supply', 'shares': {'water_supply': 0.9}}
    disagree = {'top': 'drainage_sewer', 'shares': {'drainage_sewer': 0.7, 'water_supply': 0.3}}
    ok = r.decide(x, place, disagree, 0.6, {}, 'rules', reading={'agreement': 'rules_only'})
    assert ok.auto and all(c['ok'] for c in ok.checks) and ok.chosen.office_id == 'jalkal_lko'
    d = r.decide(x, place, agree, 0.6, {}, 'llm', reading={'agreement': 'disagree'})
    assert not d.auto and 'different problems' in d.reason and d.top3[0].office_id == 'jalkal_lko'
    assert r.decide(x, place, agree, 0.6, {}, 'llm', reading={'agreement': 'critic_ai', 'critic': {'quote': 'paani'}}).auto
    d = r.decide(x, PlaceMatch(score=0.0), agree, 0.6, {}, 'rules', reading={'agreement': 'rules_only'})
    assert not d.auto and 'Place not recognised' in d.reason
    legacy = r.decide(x, place, disagree, 0.6, {}, mode='legacy')       # the v0.4 gate, kept for comparison
    assert not legacy.auto and 'disagree' in legacy.reason and not legacy.checks


def test_a_missing_fact_that_decides_the_office_is_named_not_hidden():
    """'sadak' in a city: the kind of road decides Nagar Nigam, PWD or NHAI. Arzi routes to the usual owner but says
    ownership was assumed; a rule can instead send such cases to the nodal officer (if_missing: officer)."""
    r = get_router()
    text = 'Aliganj mein sadak par bade gaddhe hain'
    x = extract_rules(text, LEX).issues[0]
    place, _ = GAZ.resolve(text)
    d = r.decide(x, place, {}, 0.5, {}, 'rules', reading={'agreement': 'rules_only'})
    facts = next(c for c in d.checks if c['id'] == 'facts')
    assert d.auto and facts['ok'] and facts['warn'] and 'Ownership assumed' in facts['text']
    row = r.match('roads', x.subcategory, 'urban', r.facts(x))
    row['if_missing'] = 'officer'
    try:
        d = r.decide(x, place, {}, 0.5, {}, 'rules', reading={'agreement': 'rules_only'})
        assert not d.auto and 'nodal officer' in d.reason
    finally:
        row.pop('if_missing')

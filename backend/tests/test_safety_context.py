"""Emergencies understood in context (v0.5, built at the hackathon on 8 Dec 2026).

A danger phrase is an emergency only when it is happening now. Past ("pichle saal aag lagi thi") and denied
("koi ghayal nahi") mentions are not; a possible danger ("gir sakti hai") or a hazard with people next to it is an
urgent risk and makes Arzi ask "is anyone in danger right now?". The four phrasings v0.4 missed are caught."""
import pytest

from arzi.extract import ground
from arzi.lexicon import get_lexicon
from arzi.places import get_gazetteer
from arzi.rules_extract import extract_rules
from arzi.safety import assess
from arzi.schemas import Danger
from arzi.text import tokenize
from arzi.triage import triage_issue

LEX = get_lexicon()
GAZ = get_gazetteer()


def tri(text, answers=None, danger=None, case_type=None):
    x = extract_rules(text, LEX)
    place, _ = GAZ.resolve(text)
    cats = [i.category for i in x.issues]
    return triage_issue(tokenize(text), x.issues[0], 0, cats, case_type or x.case_type, place, LEX, 0.75, text=text,
                        answers=answers, danger=danger)


# ---------------------------------------------------------------- happening now: emergency, in three languages
@pytest.mark.parametrize('text, etype', [
    ('बिजली का तार गिर गया है, आलमबाग', 'electric_hazard'),
    ('Gomti Nagar mein aag lag gayi hai, jaldi aao', 'fire'),
    ('घर में गैस जैसी बदबू आ रही है, अलीगंज', 'gas_leak'),
    ('kal raat se taar gira hua hai Indira Nagar mein', 'electric_hazard'),      # "since last night" = still now
    ('Since last night a live wire is hanging near the gate in Aliganj', 'electric_hazard'),
])
def test_happening_now_is_an_emergency(text, etype):
    t = tri(text)
    assert t.lane == 'emergency' and t.priority == 'P0' and t.emergency_type == etype


# ---------------------------------------------------------------- the four phrasings v0.4 missed
@pytest.mark.parametrize('text, etype', [
    ('Strong smell of gas from the pipeline in Aliganj', 'gas_leak'),
    ('A child fell into an open borewell in Chinhat', 'drowning'),
    ('Rasulpur gaon mein bachcha kuan mein gir gaya hai', 'drowning'),
    ('Aminabad mein maar peet ho rahi hai', 'violence'),
])
def test_phrasings_missed_in_v04_are_caught(text, etype):
    t = tri(text)
    assert t.lane == 'emergency' and t.emergency_type == etype


# ---------------------------------------------------------------- past or over: not an emergency, reason shown
@pytest.mark.parametrize('text, marker', [
    ('Pichle saal is gali mein aag lagi thi, Aliganj ki naali saaf karwa do', 'pichle saal'),
    ('तार गिरा था, अब ठीक हो गया है। गोमती नगर', 'तार गिरा था'),
    ('Last night a wire fell in Aliganj, it has been fixed now', 'Last night'),
    ('Pichle hafte Aminabad mein maarpeet hui thi', 'Pichle hafte'),
])
def test_past_danger_is_not_an_emergency(text, marker):
    t = tri(text)
    assert t.lane != 'emergency' and t.priority != 'P0'
    assert any('Not an emergency now' in r and marker.lower() in r.lower() for r in t.reasons)
    assert t.ask is None


# ---------------------------------------------------------------- denied: not an emergency
@pytest.mark.parametrize('text', [
    'Koi ghayal nahi hua, bas Aliganj mein sadak toot gayi hai',
    'No fire, but the transformer in Aliganj is making a noise',
    'Aliganj mein taar nahi gira hai, bas khamba jhuka hua hai',
])
def test_denied_danger_is_not_an_emergency(text):
    t = tri(text)
    assert t.lane != 'emergency'
    assert any(r.startswith('Not an emergency:') for r in t.reasons)


def test_denial_applies_only_to_its_own_words():
    # "koi ghayal nahi" denies the injury, not the live wire
    t = tri('Charbagh mein bijli ka taar gira hai aur koi ghayal nahi hai')
    assert t.lane == 'emergency' and t.emergency_type == 'electric_hazard'


def test_injured_person_not_taken_to_hospital_is_still_an_emergency():
    t = tri('Ghayal ko hospital nahi le ja rahe, khoon beh raha hai, Aliganj')
    assert t.lane == 'emergency' and t.emergency_type == 'medical'


# ---------------------------------------------------------------- possible: urgent risk, and Arzi asks
@pytest.mark.parametrize('text', [
    'Aliganj mein deewar kabhi bhi gir sakti hai',
    'Chhat girne wali hai, jarjar makaan hai Aminabad mein',
    'Aliganj mein aag lagne ka dar hai, taar purane hain',
])
def test_possible_danger_is_p1_and_asks(text):
    t = tri(text)
    assert t.lane != 'emergency' and t.priority == 'P1' and t.ask == 'danger_now'
    assert any(r.startswith('Urgent risk, not an emergency yet') for r in t.reasons)


@pytest.mark.parametrize('text', [
    'बच्चे खुले बोरवेल के पास खेल रहे हैं, ग्राम रसूलपुर',
    'Aliganj mein khula manhole hai, school ke bachche roz guzarte hain',
])
def test_hazard_with_people_next_to_it_asks(text):
    t = tri(text)
    assert t.priority == 'P1' and t.ask == 'danger_now'
    assert any(r.startswith('Danger to people') for r in t.reasons)


def test_past_danger_next_to_a_right_now_word_asks():
    t = tri('Pichle saal bhi aag lagi thi, abhi phir lag gayi hai, Aliganj')
    assert t.ask == 'danger_now'


def test_until_now_is_not_right_now():
    assert tri('Pichle saal Aliganj mein aag lagi thi, abhi tak muavza nahi mila').ask is None


# ---------------------------------------------------------------- the citizen's answer
def test_yes_makes_it_an_emergency_no_keeps_it_urgent():
    text = 'Aliganj mein deewar kabhi bhi gir sakti hai'
    yes = tri(text, answers={'danger_now': 'yes'})
    assert yes.lane == 'emergency' and yes.priority == 'P0' and yes.emergency_type == 'collapse'
    assert 'The citizen said someone is in danger right now' in yes.reasons
    no = tri(text, answers={'danger_now': 'no'})
    assert no.lane != 'emergency' and no.priority == 'P1' and no.ask is None
    assert 'The citizen said no one is in danger right now' in no.reasons


def test_no_question_without_a_reason_to_ask():
    for text in ('Gomti Nagar mein chaar din se paani nahi aa raha', 'बिजली का बिल बहुत ज़्यादा आया है, अलीगंज'):
        assert tri(text).ask is None


# ---------------------------------------------------------------- the AI can raise urgency, never lower it
def test_ai_yes_raises_a_past_reading_to_an_emergency():
    text = 'Pichle saal bhi aag lagi thi, abhi phir lag gayi hai, Aliganj'
    t = tri(text, danger=Danger(now='yes', quote='abhi phir lag gayi hai'))
    assert t.lane == 'emergency' and t.emergency_type == 'ai_flagged' and 'abhi phir lag gayi hai' in t.reasons[0]


def test_ai_no_cannot_lower_a_safety_rule():
    t = tri('Gomti Nagar mein aag lag gayi hai, jaldi aao', danger=Danger(now='no', quote=None), case_type='grievance')
    assert t.lane == 'emergency' and t.emergency_type == 'fire'


def test_ai_unsure_makes_arzi_ask():
    t = tri('Gomti Nagar mein chaar din se paani nahi aa raha', danger=Danger(now='unsure', quote=None))
    assert t.ask == 'danger_now' and t.lane != 'emergency'


def test_ai_danger_without_words_from_the_complaint_becomes_unsure():
    text = 'Gomti Nagar mein chaar din se paani nahi aa raha'
    x = extract_rules(text, LEX)
    x.danger = Danger(now='yes', quote='building is on fire')       # not in the complaint
    x, notes = ground(x, text, GAZ)
    assert x.danger.now == 'unsure' and any('danger' in n for n in notes)


def test_assessment_lists_how_each_phrase_was_read():
    sa = assess('Pichle saal aag lagi thi aur aaj phir aag lagi hai, Aliganj', LEX)
    assert [h.context for h in sa.hits] == ['past', 'current']

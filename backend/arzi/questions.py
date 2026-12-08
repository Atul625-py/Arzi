"""Questions Arzi may ask before filing (data/questions.yaml).

Arzi asks only when an answer would change the decision. For the decision questions (the kind of road, how many
people, since when, vulnerable people) it first runs every option through its own rules (pipeline.Engine) and asks
only if an option would change the office, the priority or the lane; the question that changes the most goes first.
At most two questions per complaint, never in an emergency, and every question can be skipped. The citizen's
answers are kept with the draft and applied as facts each time the complaint is read again.

Answer keys: a question about the first problem is keyed by its id ("since"); about problem n>0, "since@n"."""
from __future__ import annotations

from functools import lru_cache

import yaml

from .config import DATA_DIR

MAX_QUESTIONS = 2
SKIP = 'skip'
DECISION_ORDER = ['road_type', 'scope', 'since', 'vulnerable']
SCOPE = {'house': 'individual', 'lane': 'several_households', 'area': 'neighbourhood'}
SINCE = {'today': 0.5, 'few_days': 3.0, 'week': 10.0, 'month': 40.0}
VULNERABLE = {'elderly', 'children', 'disability', 'sick'}
SCOPE_CATEGORIES = {'water_supply', 'electricity', 'drainage_sewer', 'sanitation'}
PRIORITY_EN = {'P0': 'emergency', 'P1': 'urgent', 'P2': 'normal', 'P3': 'low'}
PRIORITY_HI = {'P0': 'आपात', 'P1': 'ज़रूरी', 'P2': 'सामान्य', 'P3': 'कम ज़रूरी'}


@lru_cache(maxsize=1)
def bank() -> dict:
    return yaml.safe_load((DATA_DIR / 'questions.yaml').read_text(encoding='utf-8'))


def split_key(key: str) -> tuple[str, int]:
    qid, _, n = key.partition('@')
    return qid, int(n) if n.isdigit() else 0


def key_for(qid: str, idx: int) -> str:
    return qid if idx == 0 or qid == 'danger_now' else f'{qid}@{idx}'


def options(qid: str, area: str | None = None) -> list[dict]:
    return [o for o in bank()[qid]['options'] if not o.get('area') or not area or o['area'] == area or area == 'unknown']


def option_ids(qid: str) -> list[str]:
    return [str(o['id']) for o in bank()[qid]['options']]


def valid_answer(key: str, answer: str) -> bool:
    qid, _ = split_key(key)
    return qid in bank() and (answer == SKIP or answer in option_ids(qid))


def label(qid: str, answer: str, hindi: bool = False) -> str:
    if answer == SKIP:
        return 'छोड़ दिया' if hindi else 'Skipped'
    o = next((o for o in bank()[qid]['options'] if str(o['id']) == answer), None)
    return (o['hi'] if hindi else o['en']) if o else answer


def payload(key: str, why_en: str | None = None, why_hi: str | None = None, area: str | None = None) -> dict:
    """The question as the citizen app shows it: text, buttons and why Arzi asks."""
    qid, idx = split_key(key)
    q = bank()[qid]
    return {'id': key, 'question': qid, 'problem': idx, 'text_hi': q['text_hi'], 'text_en': q['text_en'],
            'options': [{'id': str(o['id']), 'hi': o['hi'], 'en': o['en']} for o in options(qid, area)],
            'why_hi': why_hi or q.get('why_hi', ''), 'why_en': why_en or q.get('why_en', ''), 'skippable': True}


def asked_count(answers: dict | None) -> int:
    return len(answers or {})


# ---------------------------------------------------------------- facts
def applicable(qid: str, ix, lex) -> bool:
    """Is this fact unknown for this problem, and could it matter?"""
    if not ix.category:
        return False
    if qid == 'road_type':
        return ix.category == 'roads' and ix.road_type is None
    if qid == 'scope':
        return ix.category in SCOPE_CATEGORIES and ix.scale == 'unknown'
    if qid == 'since':
        return ix.duration_days is None
    if qid == 'vulnerable':
        cat = lex.categories.get(ix.category)
        return not ix.vulnerable and bool(cat and cat.essential) and not lex.is_individual(ix.category, ix.subcategory)
    return False


def apply_answers(ix, answers: dict | None, idx: int = 0):
    """A copy of the problem with the citizen's answers written in as facts."""
    if not answers:
        return ix
    ix = ix.model_copy(deep=True)
    for qid in DECISION_ORDER:
        ans = answers.get(key_for(qid, idx))
        if ans in (None, SKIP):
            continue
        if qid == 'road_type' and ix.category == 'roads':
            ix.road_type = ans
        elif qid == 'scope' and ans in SCOPE:
            ix.scale = SCOPE[ans]
        elif qid == 'since' and ans in SINCE:
            ix.duration_days = SINCE[ans]
        elif qid == 'vulnerable':
            ix.vulnerable = [] if ans == 'none' else ([ans] if ans in VULNERABLE else ix.vulnerable)
    return ix


def score(effects: list[dict]) -> int:
    """How much an answer could change: the office counts most, then the lane, then the priority."""
    return (4 * (len({e['office'] for e in effects}) > 1) + 2 * (len({e['lane'] for e in effects}) > 1)
            + (len({e['priority'] for e in effects}) > 1))


def explain(qid: str, effects: list[dict], offices: dict) -> dict:
    """Why Arzi asks, in the citizen's words: what each answer would lead to."""
    def grouped(field):
        out: dict = {}
        for e in effects:
            out.setdefault(e[field], []).append(e['option'])
        return out
    if len({e['office'] for e in effects}) > 1:
        g = grouped('office')
        en = '; '.join(f"{' or '.join(label(qid, o).lower() for o in opts)}: {(offices.get(oid) or {}).get('short_en', oid)}"
                       for oid, opts in g.items() if oid)
        hi = '; '.join(f"{' या '.join(label(qid, o, True) for o in opts)}: "
                       f"{(offices.get(oid) or {}).get('short_hi') or (offices.get(oid) or {}).get('name_hi', oid)}"
                       for oid, opts in g.items() if oid)
        return {'en': f'Your answer decides the office. {en[:1].upper() + en[1:]}.', 'hi': f'आपके जवाब से विभाग तय होगा। {hi}।'}
    if len({e['lane'] for e in effects}) > 1:
        return {'en': 'Your answer decides whether an officer must check it before it is sent.',
                'hi': 'आपके जवाब से तय होगा कि भेजने से पहले अधिकारी जाँच करें या नहीं।'}
    g = grouped('priority')
    en = '; '.join(f"{' or '.join(label(qid, o).lower() for o in opts)}: {PRIORITY_EN.get(p, p)}" for p, opts in g.items())
    hi = '; '.join(f"{' या '.join(label(qid, o, True) for o in opts)}: {PRIORITY_HI.get(p, p)}" for p, opts in g.items())
    return {'en': f'Your answer changes how soon it is handled. {en[:1].upper() + en[1:]}.',
            'hi': f'आपके जवाब से तय होगा कि यह कितनी ज़रूरी है। {hi}।'}

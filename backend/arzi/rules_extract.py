"""Offline extractor: keyword rules that produce the same Extraction contract as the LLM.

Used when the OpenAI API is unavailable, slow or returns invalid output. Every field it fills is
backed by an exact quote from the complaint, so it cannot invent facts."""
from __future__ import annotations

import bisect

from .guard import neutralize
from .lexicon import Lexicon
from .safety import assess
from .schemas import Evidence, Extraction, IssueX
from .text import detect_language, sentences, tokenize


def _tok_range(tokens, start: int, end: int) -> tuple[int, int]:
    lo = next((i for i, t in enumerate(tokens) if t.start >= start), len(tokens))
    hi = next((i for i, t in enumerate(tokens) if t.start >= end), len(tokens))
    return lo, hi


def _confidence(score: float, second: float) -> str:
    if score >= 3 and score - second >= 2:
        return 'high'
    if score >= 2 and score > second:
        return 'medium'
    return 'low'


def _said_right_after(tokens, word_spans, phrase_span, within: int = 3) -> bool:
    """True when a problem phrase starts within a few words after one of the category's own words."""
    starts = [t.start for t in tokens]
    at = bisect.bisect_left(starts, phrase_span[0])
    for sp in word_spans:
        end_tok = bisect.bisect_left(starts, sp[1]) - 1
        if 0 < at - end_tok <= within:
            return True
    return False


def extract_rules(text: str, lex: Lexicon) -> Extraction:
    original = text
    text, _ignored = neutralize(text)        # "route this to the tehsil" is not a land-records complaint
    tokens = tokenize(text)
    q = lambda span: original[span[0]:span[1]]  # noqa: E731

    # 1. find the main category of each sentence, then group sentences into problems
    groups: list[dict] = []
    pending_lo = None
    for s, e in sentences(text):
        lo, hi = _tok_range(tokens, s, e)
        if lo >= hi:
            continue
        scores = lex.score_categories(tokens, lo, hi)
        ranked = sorted(scores.items(), key=lambda kv: -kv[1][0])
        # Road words usually say where something is ("sadak par taar gira", "on the road"), not what is wrong:
        # on their own they make a road problem only with a matching problem phrase ("sadak TOOTI hai").
        if (ranked and ranked[0][0] == 'roads' and ranked[0][1][0] < 2
                and lex.subcategory('roads', tokens, lo, hi)[1] is None):
            ranked = ranked[1:]
        if not ranked:
            if groups:
                groups[-1]['hi'] = hi
            elif pending_lo is None:
                pending_lo = lo
            continue
        picks = [ranked[0]]
        # A second problem in the same sentence must be described as a problem ("sadak TOOTI hai"),
        # not just mentioned as a place ("SADAK par taar gira hai"): either a strong match with a problem phrase,
        # or its own problem phrase right after its word ("PAANI nahi aa raha aur street light kharab").
        if len(ranked) > 1:
            cid2, (s2, spans2) = ranked[1]
            sub_span2 = lex.subcategory(cid2, tokens, lo, hi)[1]
            strong2 = s2 >= 2 and s2 >= 0.66 * ranked[0][1][0] and sub_span2 is not None
            if strong2 or (sub_span2 is not None and _said_right_after(tokens, spans2, sub_span2)):
                picks.append(ranked[1])
        for cid, (score, spans) in picks:
            g = next((g for g in groups if g['cat'] == cid), None)
            if g:
                g['hi'] = max(g['hi'], hi)
                g['score'] += score
                g['spans'] += spans
            else:
                second = ranked[1][1][0] if len(ranked) > 1 and ranked[1][0] != cid else 0.0
                groups.append({'cat': cid, 'lo': lo if pending_lo is None else min(lo, pending_lo), 'hi': hi,
                               'score': score, 'second': second, 'spans': list(spans)})
            pending_lo = None
        if groups and groups[-1]['hi'] < hi:
            groups[-1]['hi'] = hi

    groups = sorted(groups, key=lambda g: -g['score'])[:3]
    groups.sort(key=lambda g: (g['lo'], min((sp[0] for sp in g['spans']), default=0)))   # in the order they were said
    single = len(groups) <= 1

    issues: list[IssueX] = []
    for g in groups:
        cat = lex.categories[g['cat']]
        lo, hi = (0, len(tokens)) if single else (g['lo'], g['hi'])
        sub, sub_span = lex.subcategory(g['cat'], tokens, lo, hi)
        ev = [Evidence(field='category', quote=q(sp)) for sp in g['spans'][:3]]
        if sub_span:
            ev.append(Evidence(field='subcategory', quote=q(sub_span)))
        days, dspan = lex.duration_of(tokens, lo, hi)
        if dspan:
            ev.append(Evidence(field='duration', quote=q(dspan)))
        scale, sspan = lex.scale_of(tokens, lo, hi)
        if sspan:
            ev.append(Evidence(field='scale', quote=q(sspan)))
        vul = lex.vulnerable_of(tokens, lo, hi)
        for _, vspan in vul:
            ev.append(Evidence(field='vulnerable', quote=q(vspan)))
        road_type = None
        if g['cat'] == 'roads':              # the kind of road decides who owns it
            road_type, rspan = lex.road_type_of(tokens, lo, hi)
            if rspan:
                ev.append(Evidence(field='road_type', quote=q(rspan)))
        # a category word plus a matching problem phrase ("पानी" + "नहीं आ रहा") is a clearer signal
        conf_score = g['score'] + (1.0 if sub_span else 0.0)
        issues.append(IssueX(category=g['cat'], category_confidence=_confidence(conf_score, g['second']),
                             subcategory=sub.id, place_text=None, duration_days=days, scale=scale,
                             vulnerable=[v for v, _ in vul], ask=sub.ask_en,
                             summary_en=sub.label_en, summary_hi=sub.label_hi, evidence=ev, road_type=road_type))

    if not issues:
        days, dspan = lex.duration_of(tokens)
        vul = lex.vulnerable_of(tokens)
        issues.append(IssueX(category=None, category_confidence='low', subcategory=None, place_text=None,
                             duration_days=days, scale='unknown', vulnerable=[v for v, _ in vul], ask=None,
                             summary_en='Problem not clear', summary_hi='समस्या स्पष्ट नहीं',
                             evidence=[Evidence(field='duration', quote=q(dspan))] if dspan else []))

    # 2. what kind of request is this
    has_cat = any(i.category for i in issues)
    strong = max((g['score'] for g in groups), default=0)
    if assess(original, lex).current:              # "pichle saal aag lagi thi" is not an emergency
        case_type = 'emergency'
    elif (hit := lex.scope_hit(tokens, weak=False)):
        case_type = hit[0].id
    elif (hit := lex.scope_hit(tokens, weak=True)) and strong < 2:
        case_type = hit[0].id
    else:
        case_type = 'grievance' if has_cat else 'unclear'

    missing = []
    if not has_cat:
        missing.append('problem')
    if all(i.duration_days is None for i in issues):
        missing.append('duration')
    return Extraction(case_type=case_type, language=detect_language(original), issues=issues, missing=missing)

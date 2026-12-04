"""Triage: for each problem, decide the lane and the priority.

Order is fixed so nothing can delay an emergency:
  1 safety rules (P0)  2 AI-flagged emergency (P0, a person confirms)  3 scope (redirect, only a suggestion)
  4 missing problem or place (clarify)  5 everything else goes on to clustering and the routing gate.
Priority: rules set the floor; signals the model extracted (people affected, vulnerability, duration)
can each raise priority one level, but never above P1. Only a rule or a person sets P0."""
from __future__ import annotations

from .lexicon import Lexicon
from .schemas import IssueX, PlaceMatch, Triage

ORDER = ['P3', 'P2', 'P1', 'P0']
REDIRECT_TYPES = {'rti', 'court_case', 'corruption', 'land_encroachment', 'job_or_aid_request',
                  'employee_service_matter', 'suggestion', 'central_or_other_state'}
FOLLOWUPS = {
    'problem': {'field': 'problem', 'hi': 'आपकी समस्या क्या है? कृपया एक-दो वाक्य में बताइए।',
                'en': 'What is the problem? Please describe it in a sentence or two.'},
    'place': {'field': 'place', 'hi': 'यह समस्या कहाँ है? मोहल्ला, सेक्टर, गाँव या पास की कोई जानी-मानी जगह बताइए।',
              'en': 'Where is this problem? Name the mohalla, sector, village or a nearby landmark.'},
}
VULNERABLE_HI = {'elderly': 'बुज़ुर्ग', 'children': 'बच्चे', 'disability': 'दिव्यांग', 'pregnant': 'गर्भवती', 'sick': 'बीमार'}


def higher(a: str, b: str) -> str:
    return a if ORDER.index(a) >= ORDER.index(b) else b


def raise_one(p: str) -> str:
    return ORDER[min(ORDER.index(p) + 1, ORDER.index('P1'))] if p != 'P0' else 'P0'


def owns_rule(issue_idx: int, categories: list[str | None], hint: str | None) -> bool:
    """With several problems, a safety rule belongs to the problem it is about."""
    if len(categories) == 1:
        return True
    if hint and hint in categories:
        return categories[issue_idx] == hint
    return issue_idx == 0


def triage_issue(tokens, issue: IssueX, idx: int, categories: list[str | None], case_type: str,
                 place: PlaceMatch, lex: Lexicon, place_threshold: float, text: str = '',
                 span: tuple[int, int] | None = None) -> Triage:
    lo, hi = span if span else (0, len(tokens))
    quote = lambda s: text[s[0]:s[1]] if text else ''  # noqa: E731

    # 1. safety rules, before any model
    for rule, sp in lex.p0_hits(tokens):
        if owns_rule(idx, categories, rule.extra.get('category_hint')):
            return Triage(lane='emergency', priority='P0', rule_priority='P0', emergency_type=rule.id,
                          contacts=rule.extra['contacts'], needs_confirmation=True,
                          reasons=[f"Safety rule: \"{quote(sp)}\" ({rule.label_en})"])

    # 2. the model flagged an emergency that no rule caught: treat as P0, a person confirms
    if case_type == 'emergency' and idx == 0:
        return Triage(lane='emergency', priority='P0', rule_priority=None, emergency_type='ai_flagged',
                      contacts=['112'], needs_confirmation=True,
                      reasons=['The AI flagged a possible emergency that no safety rule matched; a person must confirm'])

    # 3. out of scope: suggest the right channel, never refuse
    if case_type in REDIRECT_TYPES:
        info = lex.scope_info(case_type)
        redirect = {'type': case_type, 'label_en': info.label_en if info else case_type,
                    'channel_en': info.extra['channel_en'] if info else '', 'channel_hi': info.extra['channel_hi'] if info else '',
                    'url': info.extra.get('url') if info else None}
        return Triage(lane='redirect', priority='P3', reasons=[f"Out of scope for IGRS: {redirect['label_en']}"],
                      redirect=redirect)

    # 4. priority: rules set the floor, extracted signals raise it one level each, capped at P1
    reasons, priority, floor = [], 'P2', None
    for rule, sp in lex.hazard_hits(tokens, lo, hi):
        floor = 'P1'
        reasons.append(f"Hazard rule: \"{quote(sp)}\" ({rule.label_en})")
        break
    cat = lex.categories.get(issue.category) if issue.category else None
    if issue.scale in ('several_households', 'neighbourhood'):
        priority = raise_one(priority)
        reasons.append('Many people affected' if issue.scale == 'several_households' else 'A whole area is affected')
    if issue.vulnerable:
        priority = raise_one(priority)
        reasons.append('Vulnerable people: ' + ', '.join(issue.vulnerable))
    if cat and issue.duration_days is not None and issue.duration_days >= cat.long_after_days:
        priority = raise_one(priority)
        reasons.append(f"Open {issue.duration_days:g} days (limit for {cat.label_en.lower()}: {cat.long_after_days:g})")
    if cat and cat.essential and not reasons:
        reasons.append(f"Essential service: {cat.label_en.lower()}")
    if floor:
        priority = higher(priority, floor)

    # 5. missing problem or place: ask one question
    if not issue.category:
        return Triage(lane='clarify', priority=priority, rule_priority=floor, reasons=reasons + ['Problem not clear'],
                      followup=FOLLOWUPS['problem'])
    if place.score < place_threshold or place.area_type == 'unknown':
        return Triage(lane='clarify', priority=priority, rule_priority=floor, reasons=reasons + ['Place not recognised'],
                      followup=FOLLOWUPS['place'])
    return Triage(lane='route', priority=priority, rule_priority=floor, reasons=reasons)

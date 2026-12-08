"""The AI critic (v0.5): one adversarial second look, only when the two readers disagree.

Every complaint is read twice: by the AI reader (Gemini or OpenAI) and by the keyword rules, which cost nothing and do
not depend on the AI. When both name the same problems, no critic is needed. When they differ, one more AI call is
asked which reading describes what the citizen is complaining about now, with the words that decide it.

Guardrails: the critic can only choose between the two readings (it cannot invent a problem type or an office); its
quote must be found in the complaint, or its answer counts as "unsure"; the responsibility rules still choose the
office; one pass, never a debate; with no key, or ARZI_CRITIC=off, it is skipped and disagreement goes to a person.
Emergencies never wait for it: the safety rules run on their own, before and regardless of any AI."""
from __future__ import annotations

from rapidfuzz import fuzz


def categories(x) -> list[str]:
    return sorted(i.category for i in x.issues if i.category)


def reading_text(x, labels: dict) -> str:
    lines = []
    for n, ix in enumerate(x.issues, 1):
        quote = next((e.quote for e in ix.evidence if e.field == 'category'), '')
        lines.append(f'{n}. {labels.get(ix.category, ix.category or "problem not clear")}'
                     + (f' / {ix.subcategory}' if ix.subcategory else '') + (f' (words: "{quote}")' if quote else ''))
    return '\n'.join(lines) or '(no problem found)'


def settle(llm, text: str, ai_x, rules_x, labels: dict) -> tuple[str, object, dict]:
    """Returns (agreement, the extraction to use, what the critic said)."""
    if categories(ai_x) == categories(rules_x):
        return 'agree', ai_x, {}
    if not llm.available or getattr(llm.s, 'critic', 'auto') == 'off':
        return 'disagree', ai_x, {}
    try:
        verdict = llm.critique(text, reading_text(ai_x, labels), reading_text(rules_x, labels))
    except Exception as e:   # noqa: BLE001
        return 'critic_unsure', ai_x, {'error': type(e).__name__}
    quote = (verdict.get('quote') or '').strip()
    grounded = len(quote) >= 3 and fuzz.partial_ratio(quote.lower(), text.lower()) >= 90
    info = {'choice': verdict.get('choice'), 'reason': (verdict.get('reason') or '')[:300], 'quote': quote if grounded else ''}
    if verdict.get('choice') == 'A' and grounded:
        return 'critic_ai', ai_x, info
    if verdict.get('choice') == 'B' and grounded and categories(rules_x):
        return 'critic_rules', rules_x, info
    return 'critic_unsure', ai_x, info

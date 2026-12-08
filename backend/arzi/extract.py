"""Extraction with a safety net: the LLM when available, rules otherwise, and an evidence check that
removes any detail the complaint does not actually say."""
from __future__ import annotations

from rapidfuzz import fuzz

from .lexicon import Lexicon
from .llm import LLMClient, LLMError
from .places import Gazetteer
from .rules_extract import extract_rules
from .schemas import Extraction
from .text import fold_text


def _quote_ok(quote: str, hay: str) -> bool:
    fq = fold_text(quote)
    if not fq:
        return False
    return fq in hay or fuzz.partial_ratio(fq, hay) >= 90


def ground(x: Extraction, text: str, gaz: Gazetteer) -> tuple[Extraction, list[str]]:
    """Drop fields that are not supported by the complaint's own words."""
    hay = fold_text(text)
    notes: list[str] = []
    text_place, _ = gaz.search(text)
    for n, issue in enumerate(x.issues, 1):
        kept = [e for e in issue.evidence if _quote_ok(e.quote, hay)]
        if len(kept) < len(issue.evidence):
            notes.append(f'problem {n}: removed {len(issue.evidence) - len(kept)} quote(s) not found in the complaint')
        issue.evidence = kept
        fields = {e.field for e in kept}
        if issue.place_text and not _quote_ok(issue.place_text, hay):
            m, _ = gaz.search(issue.place_text)
            if not (m.name and m.name == text_place.name):
                notes.append(f'problem {n}: dropped place "{issue.place_text}" (not in the complaint)')
                issue.place_text = None
        if issue.duration_days is not None and 'duration' not in fields:
            notes.append(f'problem {n}: dropped duration (no supporting words)')
            issue.duration_days = None
        if issue.vulnerable and 'vulnerable' not in fields:
            notes.append(f'problem {n}: dropped vulnerable groups (no supporting words)')
            issue.vulnerable = []
        if issue.scale != 'unknown' and 'scale' not in fields:
            notes.append(f'problem {n}: scale set to unknown (no supporting words)')
            issue.scale = 'unknown'
        if issue.road_type is not None and ('road_type' not in fields or issue.category != 'roads'):
            notes.append(f'problem {n}: dropped the kind of road (no supporting words)')
            issue.road_type = None
    if x.danger is not None and x.danger.now == 'yes' and not (x.danger.quote and _quote_ok(x.danger.quote, hay)):
        notes.append('danger: the AI said "danger now" without words from the complaint; treated as unsure')
        x.danger.now, x.danger.quote = 'unsure', None    # unsure still makes Arzi ask; it never lowers urgency
    if any(i.place_text is None for i in x.issues) and 'place' not in x.missing and not text_place.name:
        x.missing.append('place')
    return x, notes


def run_extraction(text: str, llm: LLMClient, lex: Lexicon, gaz: Gazetteer, examples: list[dict]):
    """Returns (extraction, source 'llm' | 'rules', notes)."""
    notes: list[str] = []
    if llm.available:
        try:
            x = llm.extract(text, lex.prompt_catalogue(), examples)
            x.issues = [i for i in x.issues if i.category is None or i.category in lex.categories][:3]
            for i in x.issues:
                if i.category and (i.subcategory is None or lex.categories[i.category].sub(i.subcategory) is None):
                    i.subcategory = lex.categories[i.category].default_sub.id
            if x.issues:
                x, g = ground(x, text, gaz)
                return x, 'llm', notes + g
            notes.append('LLM returned no problems; used rules')
        except LLMError as e:
            notes.append(f'LLM unavailable ({e}); used rules')
    return extract_rules(text, lex), 'rules', notes

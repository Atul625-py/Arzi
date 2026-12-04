"""Mask personal identifiers before any model sees the text.

Aadhaar numbers are recognised by the Verhoeff checksum that every valid Aadhaar carries, so other
12-digit numbers (meter or account numbers that help resolve the complaint) are left alone.
Masking fails closed: callers must not send text to a model if mask() raises."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .text import DEV_DIGITS, tokenize

# ---------------------------------------------------------------- Verhoeff
_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
      [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
      [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
      [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
      [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
      [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]
_INV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]


def verhoeff_valid(num: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def verhoeff_check_digit(num: str) -> str:
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _D[c][_P[(i + 1) % 8][int(ch)]]
    return str(_INV[c])


# ---------------------------------------------------------------- patterns (run on a digit-normalised copy)
_AADHAAR = re.compile(r'(?<!\d)[2-9]\d{3}[ \-]?\d{4}[ \-]?\d{4}(?!\d)')
_PHONE = re.compile(r'(?<![\d+])(?:\+?91[ \-]?|0)?[6-9](?:[ \-]?\d){9}(?!\d)')
_EMAIL = re.compile(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}')
_PAN = re.compile(r'(?<![A-Za-z0-9])[A-Za-z]{5}\d{4}[A-Za-z](?![A-Za-z0-9])')

_NAME_MARKERS = {'प्रार्थी', 'प्रार्थिनी', 'प्रार्थि', 'निवेदक', 'निवेदिका', 'आवेदक', 'आवेदिका', 'naam', 'nam', 'name',
                 'applicant', 'prarthi'}
_NAME_STOP = {'पुत्र', 'पुत्री', 'पत्नी', 'निवासी', 'ग्राम', 'मो', 'मोबाइल', 'फोन', 'फ़ोन', 'पता', 'दिनांक', 'हस्ताक्षर', 'श्री',
              'श्रीमती', 'son', 'daughter', 'wife', 'resident', 'village', 'mob', 'mobile', 'phone', 'ph', 'no', 'number',
              'address', 'date', 'shri', 'smt', 's', 'd', 'w', 'o', 'is', 'hai', 'mera', 'my'}


@dataclass
class MaskResult:
    text: str
    items: list[dict] = field(default_factory=list)   # {token, type, value, start, end} in ORIGINAL text

    def public_items(self) -> list[dict]:
        return [{'token': i['token'], 'type': i['type']} for i in self.items]


def _name_spans(text: str) -> list[tuple[int, int]]:
    toks = tokenize(text)
    spans = []
    for i, t in enumerate(toks):
        if t.text.lower() in _NAME_MARKERS or t.folded in _NAME_MARKERS:
            j, words = i + 1, []
            while j < len(toks) and len(words) < 3:
                w = toks[j]
                if w.text.lower() in _NAME_STOP or w.folded in _NAME_STOP or any(c.isdigit() for c in w.text):
                    break
                gap = text[toks[j - 1].end:w.start]
                if any(p in gap for p in '\n,।.;') and words:
                    break
                words.append(w)
                j += 1
            if words:
                spans.append((words[0].start, words[-1].end))
    return spans


def mask(text: str) -> MaskResult:
    """Replace identifiers with numbered tokens such as [PHONE_1]. Returns the masked text and the
    originals (which must go only to the encrypted vault)."""
    norm = text.translate(DEV_DIGITS)          # same length: offsets stay valid
    found: list[tuple[int, int, str]] = []

    def taken(s, e):
        return any(not (e <= a or s >= b) for a, b, _ in found)

    for m in _AADHAAR.finditer(norm):
        digits = re.sub(r'\D', '', m.group())
        if len(digits) == 12 and verhoeff_valid(digits):
            found.append((m.start(), m.end(), 'AADHAAR'))
    for m in _PHONE.finditer(norm):
        if not taken(m.start(), m.end()):
            found.append((m.start(), m.end(), 'PHONE'))
    for m in _EMAIL.finditer(norm):
        if not taken(m.start(), m.end()):
            found.append((m.start(), m.end(), 'EMAIL'))
    for m in _PAN.finditer(norm):
        g = m.group()
        if g[:5].isalpha() and g[5:9].isdigit() and not taken(m.start(), m.end()) and (g.isupper() or g.islower()):
            found.append((m.start(), m.end(), 'PAN'))
    for s, e in _name_spans(text):
        if not taken(s, e):
            found.append((s, e, 'NAME'))

    found.sort()
    counters: dict[str, int] = {}
    items = []
    for s, e, kind in found:
        counters[kind] = counters.get(kind, 0) + 1
        items.append({'token': f'[{kind}_{counters[kind]}]', 'type': kind, 'value': text[s:e], 'start': s, 'end': e})
    out, last = [], 0
    for it in items:
        out.append(text[last:it['start']])
        out.append(it['token'])
        last = it['end']
    out.append(text[last:])
    return MaskResult(''.join(out), items)

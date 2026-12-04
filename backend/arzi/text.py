"""Text utilities that let one set of rules read Hindi (Devanagari), Hinglish and English.

Matching works on tokens after "folding": spelling variants that people use interchangeably
(paani/pani, बुज़ुर्ग/बुजुर्ग, खण्ड/खंड, ी/ि) become the same token. Matching is token-based, so
'आग' (fire) never matches inside 'आगे' (ahead)."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

DEV_DIGITS = str.maketrans('०१२३४५६७८९', '0123456789')

_DEV_LONG_TO_SHORT = str.maketrans({'ी': 'ि', 'ू': 'ु', 'ई': 'इ', 'ऊ': 'उ', 'ॉ': 'ो', 'ऑ': 'ओ', 'ँ': 'ं', 'ॅ': 'े'})
_NASAL_CLUSTER = re.compile('[ङञणनम]्(?=[क-ह])')
_LATIN_RULES = [('chch', 'ch'), ('chh', 'ch'), ('aa', 'a'), ('ee', 'i'), ('ii', 'i'), ('oo', 'u'), ('uu', 'u'),
                ('w', 'v'), ('z', 'j'), ('q', 'k')]
_LATIN_SPECIAL = {'nahin': 'nahi', 'nhi': 'nahi', 'nahee': 'nahi', 'mai': 'mein', 'me': 'mein', 'men': 'mein',
                  'hain': 'hai', 'he': 'hai'}


def is_devanagari(ch: str) -> bool:
    return 'ऀ' <= ch <= 'ॿ'


def _is_word_char(ch: str) -> bool:
    cat = unicodedata.category(ch)
    return cat[0] in ('L', 'M', 'N')


def fold_token(tok: str) -> str:
    """Fold one token to a canonical spelling."""
    tok = unicodedata.normalize('NFC', tok).translate(DEV_DIGITS)
    if any(is_devanagari(c) for c in tok):
        tok = tok.replace('़', '')                 # nukta: ज़ -> ज, ड़ -> ड
        tok = unicodedata.normalize('NFC', tok).replace('़', '')
        tok = _NASAL_CLUSTER.sub('ं', tok)              # खण्ड -> खंड, इन्दिरा -> इंदिरा
        return tok.translate(_DEV_LONG_TO_SHORT)
    t = tok.lower()
    t = _LATIN_SPECIAL.get(t, t)
    for a, b in _LATIN_RULES:
        t = t.replace(a, b)
    t = re.sub(r'([a-z])\1+', r'\1', t)                   # bijjli -> bijli, gaddha -> gadha
    return _LATIN_SPECIAL.get(t, t)


@dataclass(frozen=True)
class Token:
    text: str      # as written
    folded: str
    start: int
    end: int


def tokenize(text: str) -> list[Token]:
    """Split into word tokens. Letters, combining marks (Hindi vowel signs) and digits form words."""
    out, i, n = [], 0, len(text)
    while i < n:
        if _is_word_char(text[i]):
            j = i
            while j < n and _is_word_char(text[j]):
                j += 1
            raw = text[i:j]
            out.append(Token(raw, fold_token(raw), i, j))
            i = j
        else:
            i += 1
    return out


def fold_text(text: str) -> str:
    return ' '.join(t.folded for t in tokenize(text))


# ------------------------------------------------------------------ phrases
@dataclass(frozen=True)
class Phrase:
    source: str
    parts: tuple   # ((folded, is_prefix), ...)


def compile_phrase(phrase: str) -> Phrase:
    parts = []
    for raw in str(phrase).split():
        prefix = raw.endswith('*')
        raw = raw.rstrip('*')
        toks = tokenize(raw)
        for k, t in enumerate(toks):
            parts.append((t.folded, prefix and k == len(toks) - 1))
    return Phrase(str(phrase), tuple(parts))


def _tok_match(tok: str, part: tuple) -> bool:
    folded, prefix = part
    if prefix:
        return tok.startswith(folded) if folded else False
    return tok == folded


def find_phrase(tokens: list[Token], phrase: Phrase, max_gap: int = 2, lo: int = 0, hi: int | None = None):
    """Return (start_char, end_char) of the first match of phrase in tokens[lo:hi], allowing up to
    max_gap unrelated tokens between consecutive phrase words, or None."""
    if not phrase.parts:
        return None
    hi = len(tokens) if hi is None else hi
    first = phrase.parts[0]
    for i in range(lo, hi):
        if not _tok_match(tokens[i].folded, first):
            continue
        j, ok, last = i, True, i
        for part in phrase.parts[1:]:
            found = False
            for k in range(j + 1, min(hi, j + 2 + max_gap)):
                if _tok_match(tokens[k].folded, part):
                    j = last = k
                    found = True
                    break
            if not found:
                ok = False
                break
        if ok:
            return tokens[i].start, tokens[last].end
    return None


# ------------------------------------------------------------------ sentences and language
_SENT_SPLIT = re.compile(r'[।\.\?\!\n;]+')


def sentences(text: str) -> list[tuple[int, int]]:
    spans, start = [], 0
    for m in _SENT_SPLIT.finditer(text):
        if text[start:m.start()].strip():
            spans.append((start, m.start()))
        start = m.end()
    if text[start:].strip():
        spans.append((start, len(text)))
    return spans or [(0, len(text))]


_HINGLISH_MARKERS = {'hai', 'nahi', 'mein', 'ka', 'ki', 'ke', 'ko', 'se', 'aur', 'raha', 'rahi', 'gaya', 'gayi', 'kar',
                     'kripya', 'bahut', 'din', 'ghar', 'hamare', 'hamara', 'mera', 'meri', 'bhi', 'koi', 'par'}


def detect_language(text: str) -> str:
    dev = sum(1 for c in text if is_devanagari(c) and unicodedata.category(c)[0] == 'L')
    lat = sum(1 for c in text if c.isascii() and c.isalpha())
    total = dev + lat
    if total == 0:
        return 'mixed'
    if dev / total > 0.85:
        return 'hi'
    if lat / total > 0.85:
        words = {t.folded for t in tokenize(text)}
        return 'hi-Latn' if len(words & _HINGLISH_MARKERS) >= 2 else 'en'
    return 'mixed'


# ------------------------------------------------------------------ romanization (for embeddings and fuzzy matching)
_CONS = dict(zip('कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह',
                 ['k', 'kh', 'g', 'gh', 'n', 'ch', 'chh', 'j', 'jh', 'n', 't', 'th', 'd', 'dh', 'n', 't', 'th', 'd', 'dh', 'n',
                  'p', 'f', 'b', 'bh', 'm', 'y', 'r', 'l', 'v', 'sh', 'sh', 's', 'h']))
_VSIGN = {'ा': 'a', 'ि': 'i', 'ी': 'i', 'ु': 'u', 'ू': 'u', 'ृ': 'ri', 'े': 'e', 'ै': 'ai', 'ो': 'o', 'ौ': 'au', 'ॉ': 'o', 'ॅ': 'e'}
_VIND = {'अ': 'a', 'आ': 'a', 'इ': 'i', 'ई': 'i', 'उ': 'u', 'ऊ': 'u', 'ऋ': 'ri', 'ए': 'e', 'ऐ': 'ai', 'ओ': 'o', 'औ': 'au', 'ऑ': 'o'}


def romanize(text: str) -> str:
    """Rough Devanagari -> Latin, with final-schwa deletion. Good enough for fuzzy matching."""
    text = unicodedata.normalize('NFC', text).replace('़', '')
    out, chars, i = [], list(text), 0
    while i < len(chars):
        c = chars[i]
        if c in _CONS:
            out.append(_CONS[c])
            nxt = chars[i + 1] if i + 1 < len(chars) else ''
            if nxt in _VSIGN:
                out.append(_VSIGN[nxt])
                i += 2
                continue
            if nxt == '्':
                i += 2
                continue
            word_end = not nxt or not (is_devanagari(nxt) and (nxt in _CONS or nxt in _VSIGN or nxt in 'ंँः'))
            if not word_end:
                out.append('a')
            i += 1
            continue
        if c in _VIND:
            out.append(_VIND[c])
        elif c in 'ंँ':
            out.append('n')
        elif c == 'ः':
            out.append('h')
        elif c in '्':
            pass
        else:
            out.append(c.translate(DEV_DIGITS))
        i += 1
    return ''.join(out)

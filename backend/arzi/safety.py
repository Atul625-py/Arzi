"""Safety: is anyone in danger right now?

The safety rules in data/emergency.yaml run before any AI model. Since v0.5 every rule phrase is read in the
context of the words around it instead of being treated as an emergency wherever it appears:

  current   "taar gira hai", "aag lag gayi hai, jaldi aao"            -> emergency (P0). Also the default: with no
                                                                         word saying otherwise, a phrase counts as now
  possible  "deewar kabhi bhi gir sakti hai", "aag lagne ka dar hai"   -> urgent risk (P1); Arzi asks the citizen
                                                                         "is anyone in danger right now?"
  past      "pichle saal aag lagi thi", "taar gira tha, ab theek hai"  -> not an emergency now (the reason is shown)
  denied    "koi ghayal nahi hua", "no fire"                           -> not an emergency (the reason is shown)

A hazard (open borewell, open manhole, leaning pole) with people next to it ("bachche paas mein khelte hain") is an
urgent risk too, and so is a past danger mentioned next to a "right now" word: in both cases Arzi asks instead of
guessing. Doubt resolves towards safety, and an AI model may raise urgency but never lower it (see triage.py)."""
from __future__ import annotations

from dataclasses import dataclass, field

from .lexicon import Lexicon
from .text import Phrase, Token, compile_phrase, find_phrase, fold_token, tokenize

_BOUNDARY_CHARS = set(',.;:!?।|\n()')


def _fold_set(words) -> set[str]:
    return {fold_token(w) for w in words}


def _phrases(words) -> list[Phrase]:
    return [compile_phrase(w) for w in words]


# words that end a clause (so "taar gira hai aur koi ghayal nahi" denies the injury, not the wire)
CONJUNCTIONS = _fold_set(['lekin', 'magar', 'kintu', 'parantu', 'but', 'however', 'though', 'although', 'aur', 'and',
                          'लेकिन', 'मगर', 'किंतु', 'परंतु', 'और', 'jabki', 'जबकि', 'whereas'])
# a negation right after the danger words: "aag nahi lagi", "koi ghayal nahi hua", "taar nahi gira"
NEG_AFTER = _fold_set(['nahi', 'nahin', 'nhi', 'नहीं', 'नही'])
# a negation just before them (English): "no fire", "not on fire", "nobody injured", "no one hurt"
NEG_BEFORE = _fold_set(['no', 'not', 'nobody', 'none', 'never', 'without', 'isn', 'wasn', 'aren', 'weren', 'didn',
                        'don', 'doesn', 'hasn', 'haven', 'hadn'])
# a modal at the verb: "gir sakti hai", "girne wali hai" / "could collapse", "risk of fire"
MODAL_AFTER = _fold_set(['sakta', 'sakti', 'sakte', 'सकता', 'सकती', 'सकते', 'wala', 'wali', 'wale', 'वाला', 'वाली', 'वाले'])
MODAL_BEFORE = _fold_set(['may', 'might', 'could', 'can', 'likely', 'about', 'risk', 'danger', 'chance', 'fear', 'threat',
                          'possible', 'possibility'])
# Hindi past auxiliaries right after the verb: "aag lagi thi", "taar gira tha" (Latin "the" is left out: English article)
PAST_AUX = _fold_set(['tha', 'thi', 'था', 'थी', 'थे'])

CURRENT = _phrases(['abhi', 'अभी', 'right now', 'currently', 'at the moment', 'at this moment', 'turant', 'तुरंत',
                    'jaldi', 'जल्दी', 'bachao', 'बचाओ', 'help', 'madad karo', 'मदद करो', 'please come', 'emergency',
                    'ho raha', 'ho rahi', 'हो रहा', 'हो रही', 'ab bhi', 'अब भी', 'still', 'aaj', 'आज', 'is burning',
                    'on fire', 'jal raha', 'jal rahi', 'जल रहा', 'जल रही', 'happening now'])
PAST = _phrases(['pichle saal', 'pichhle saal', 'पिछले साल', 'pichle mahine', 'पिछले महीने', 'pichle hafte',
                 'पिछले हफ्ते', 'pichli baar', 'पिछली बार', 'last year', 'last month', 'last week', 'last time',
                 'years ago', 'months ago', 'weeks ago', 'days ago', 'saal pehle', 'साल पहले', 'mahine pehle',
                 'महीने पहले', 'hafte pehle', 'हफ्ते पहले', 'din pehle', 'दिन पहले', 'pehle bhi', 'पहले भी', 'earlier',
                 'previously', 'in the past', 'used to', 'kal raat', 'कल रात', 'last night', 'yesterday', 'parso',
                 'परसों', 'pichli raat', 'पिछली रात', 'kuch samay pehle', 'कुछ समय पहले'])
# "kal raat se", "since last night": says how long a danger has lasted, not that it ended
SINCE_AFTER = _fold_set(['se', 'से'])
SINCE_BEFORE = _fold_set(['since', 'from'])
# the danger is over: searched in the next few words, even across a full stop ("taar gira tha. Ab theek hai.")
RESOLVED = _phrases(['ab theek', 'ab thik', 'अब ठीक', 'theek ho gaya', 'thik ho gaya', 'theek ho gayi', 'ठीक हो गया',
                     'ठीक हो गई', 'theek kar diya', 'thik kar diya', 'ठीक कर दिया', 'repair ho gaya', 'repair kar diya',
                     'has been fixed', 'was fixed', 'now fixed', 'got fixed', 'been repaired', 'was repaired',
                     'bujh gayi', 'bujh gai', 'बुझ गई', 'bujha diya', 'बुझा दिया', 'bujha di', 'put out', 'extinguished',
                     'under control', 'kaabu mein', 'काबू में', 'control mein', 'mil gaya', 'mil gayi', 'मिल गया',
                     'मिल गई', 'was found', 'been found', 'is safe', 'safe now', 'ab surakshit', 'अब सुरक्षित',
                     'hata diya', 'हटा दिया'])
POSSIBLE = _phrases(['kabhi bhi', 'कभी भी', 'khatra', 'खतरा', 'dar hai', 'डर है', 'dar lag', 'डर लग', 'aashanka',
                     'आशंका', 'sambhavna', 'संभावना', 'सम्भावना', 'risk', 'danger of', 'chance of', 'likely', 'about to',
                     'going to', 'threat', 'afraid', 'fear', 'hazard', 'warna', 'वरना', 'nahi to', 'नहीं तो',
                     'na ho jaye', 'na lag jaye', 'ho jayega', 'हो जाएगा', 'ho sakta', 'हो सकता'])
# a "right now" word near a past or denied danger: Arzi asks instead of deciding ("abhi tak" = "until now" is skipped)
NOW_STRONG = _phrases(['abhi', 'अभी', 'right now', 'jaldi aao', 'jaldi aaiye', 'जल्दी आओ', 'जल्दी आइए', 'bachao',
                       'बचाओ', 'help', 'turant', 'तुरंत', 'please hurry', 'come quickly', 'phir se lag', 'phir lag',
                       'फिर से लग', 'फिर लग', 'dobara lag', 'दोबारा लग', 'again'])
_UNTIL = _fold_set(['tak', 'तक'])
# people next to a hazard
PEOPLE_NEAR = _phrases(['bachch*', 'बच्च*', 'children', 'kids', 'child', 'school', 'स्कूल', 'students', 'chhatr*',
                        'छात्र*', 'khelte', 'खेलते', 'khel rah*', 'खेल रह*', 'playing', 'aate jaate', 'आते जाते',
                        'guzar*', 'गुजर*', 'passersby', 'pedestrians', 'raahgir*', 'राहगीर*', 'log chalte',
                        'people walk*', 'walk past', 'pass by'])


@dataclass
class Hit:
    rule_id: str
    label_en: str
    label_hi: str
    contacts: list[str]
    category_hint: str | None
    quote: str
    context: str             # current | possible | past | denied
    marker: str | None       # the words that decided the context (None: nothing said otherwise, so "current")
    start: int
    end: int
    risk_en: str = ''        # the name of the danger when it is only possible ("Risk of collapse")
    risk_hi: str = ''

    def reason(self) -> str:
        if self.context == 'current':
            tail = f', read as happening now ("{self.marker}")' if self.marker else ''
            return f'Safety rule: "{self.quote}" ({self.label_en}){tail}'
        if self.context == 'possible':
            return f'Urgent risk, not an emergency yet: "{self.marker or self.quote}" ({self.label_en})'
        if self.context == 'past':
            return f'Not an emergency now: "{self.marker}" says it is over or happened before ({self.label_en})'
        return f'Not an emergency: "{self.marker}" ({self.label_en} denied)'

    def as_dict(self) -> dict:
        return {'rule': self.rule_id, 'label_en': self.label_en, 'label_hi': self.label_hi, 'quote': self.quote,
                'context': self.context, 'marker': self.marker, 'risk_en': self.risk_en, 'risk_hi': self.risk_hi}


@dataclass
class Safety:
    hits: list[Hit] = field(default_factory=list)
    hazards: list[dict] = field(default_factory=list)      # {rule, label_en, quote}
    people: str | None = None                                # people next to a hazard, as said
    now_hint: str | None = None                              # a "right now" word near a past or denied danger

    @property
    def current(self) -> list[Hit]:
        return [h for h in self.hits if h.context == 'current']

    @property
    def possible(self) -> list[Hit]:
        return [h for h in self.hits if h.context == 'possible']

    @property
    def ask(self) -> bool:
        """True when Arzi should ask "is anyone in danger right now?" rather than decide alone."""
        if self.current:
            return False
        return bool(self.possible) or bool(self.people and (self.hazards or self.hits)) or bool(self.now_hint and self.hits)

    def as_dict(self) -> dict:
        return {'hits': [h.as_dict() for h in self.hits], 'hazards': self.hazards, 'people': self.people,
                'now_hint': self.now_hint, 'ask': self.ask}


# ---------------------------------------------------------------- helpers
def _boundary(text: str, tokens: list[Token], i: int, j: int) -> bool:
    return any(ch in _BOUNDARY_CHARS for ch in text[tokens[i].end:tokens[j].start])


def _clause(text: str, tokens: list[Token], a: int, b: int) -> tuple[int, int]:
    """Token range [lo, hi) of the clause that holds tokens a..b."""
    lo = a
    while lo > 0 and not _boundary(text, tokens, lo - 1, lo) and tokens[lo - 1].folded not in CONJUNCTIONS:
        lo -= 1
    hi = b + 1
    while hi < len(tokens) and not _boundary(text, tokens, hi - 1, hi) and tokens[hi].folded not in CONJUNCTIONS:
        hi += 1
    return lo, hi


def _sentence(text: str, tokens: list[Token], a: int, b: int, extra_after: int = 0,
              extra_before: int = 0) -> tuple[int, int]:
    """Token range of the sentence holding a..b, widened by whole sentences before and after."""
    stops = set('.!?।\n')

    def stop(i, j):
        return any(ch in stops for ch in text[tokens[i].end:tokens[j].start])
    lo, left = a, extra_before
    while lo > 0:
        if stop(lo - 1, lo):
            if left == 0:
                break
            left -= 1
        lo -= 1
    hi, left = b + 1, extra_after
    while hi < len(tokens):
        if stop(hi - 1, hi):
            if left == 0:
                break
            left -= 1
        hi += 1
    return lo, hi


def _tok_index(tokens: list[Token], start: int, end: int) -> tuple[int, int]:
    a = next(i for i, t in enumerate(tokens) if t.start == start)
    b = next(i for i, t in enumerate(tokens) if t.end == end)
    return a, b


def _all_spans(tokens: list[Token], phrase: Phrase, max_gap: int = 2) -> list[tuple[int, int]]:
    out, lo = [], 0
    while lo < len(tokens):
        sp = find_phrase(tokens, phrase, max_gap=max_gap, lo=lo)
        if not sp:
            break
        out.append(sp)
        lo = next(i for i, t in enumerate(tokens) if t.start == sp[0]) + 1
    return out


def _find(tokens: list[Token], phrases: list[Phrase], lo: int, hi: int):
    for p in phrases:
        sp = find_phrase(tokens, p, max_gap=0, lo=max(lo, 0), hi=min(hi, len(tokens)))
        if sp:
            return sp
    return None


def _find_all(tokens: list[Token], phrases: list[Phrase], lo: int, hi: int):
    out = []
    for p in phrases:
        k = max(lo, 0)
        while k < min(hi, len(tokens)):
            sp = find_phrase(tokens, p, max_gap=0, lo=k, hi=min(hi, len(tokens)))
            if not sp:
                break
            out.append(sp)
            k = next(i for i, t in enumerate(tokens) if t.start == sp[0]) + 1
    return out


def context_of(text: str, tokens: list[Token], a: int, b: int, phrase: Phrase) -> tuple[str, str | None]:
    """Read the words around a danger phrase (tokens a..b). Returns (context, marker)."""
    lo, hi = _clause(text, tokens, a, b)
    q = lambda s, e: text[s:e]  # noqa: E731
    parts = {p[0] for p in phrase.parts}
    # 1 denied: "aag nahi lagi", "koi ghayal nahi hua", "no fire" (phrases that are negative by nature, such as
    #   "saans nahi" = not breathing, are never read as denied)
    if not parts & NEG_AFTER:
        for k in range(a + 1, b):
            if tokens[k].folded in NEG_AFTER:
                return 'denied', q(tokens[a].start, tokens[b].end)
        for k in range(b + 1, min(hi, b + 3)):
            if tokens[k].folded in NEG_AFTER:
                return 'denied', q(tokens[a].start, tokens[k].end)
        for k in range(max(lo, a - 3), a):
            if tokens[k].folded in NEG_BEFORE:
                return 'denied', q(tokens[k].start, tokens[b].end)
    # 2 a modal at the verb: "gir sakti hai", "girne wali hai", "could collapse", "risk of fire"
    for k in range(b + 1, min(hi, b + 4)):
        if tokens[k].folded in MODAL_AFTER:
            return 'possible', q(tokens[a].start, tokens[k].end)
    for k in range(max(lo, a - 3), a):
        if tokens[k].folded in MODAL_BEFORE:
            return 'possible', q(tokens[k].start, tokens[b].end)
    w_lo, w_hi = max(lo, a - 6), min(hi, b + 7)
    # 3 happening now
    sp = _find(tokens, CURRENT, w_lo, w_hi)
    if sp:
        return 'current', q(*sp)
    # 4 over, or in the past
    for sp in _find_all(tokens, PAST, w_lo, w_hi):
        i, j = _tok_index(tokens, *sp)
        since = (j + 1 < len(tokens) and tokens[j + 1].folded in SINCE_AFTER) or \
                (i > 0 and tokens[i - 1].folded in SINCE_BEFORE)
        if since:
            return 'current', q(tokens[i - 1].start if tokens[i - 1].folded in SINCE_BEFORE and i > 0 else sp[0],
                                tokens[j + 1].end if j + 1 < len(tokens) and tokens[j + 1].folded in SINCE_AFTER else sp[1])
        return 'past', q(*sp)
    for k in range(b + 1, min(hi, b + 4)):
        if tokens[k].folded in PAST_AUX:
            return 'past', q(tokens[a].start, tokens[k].end)
    sp = _find(tokens, RESOLVED, b + 1, b + 13)
    if sp:
        return 'past', q(*sp)
    # 5 a risk, not an event
    sp = _find(tokens, POSSIBLE, w_lo, w_hi)
    if sp:
        return 'possible', q(*sp)
    return 'current', None


def _now_hint(text: str, tokens: list[Token], a: int, b: int) -> str | None:
    lo, hi = _sentence(text, tokens, a, b, extra_after=1)
    for sp in _find_all(tokens, NOW_STRONG, lo, hi):
        _i, j = _tok_index(tokens, *sp)
        if j + 1 < len(tokens) and tokens[j + 1].folded in _UNTIL:     # "abhi tak" = "until now"
            continue
        return text[sp[0]:sp[1]]
    return None


def assess(text: str, lex: Lexicon, tokens: list[Token] | None = None) -> Safety:
    """Every safety-rule phrase in the complaint, each read in context, plus hazards and people at risk."""
    tokens = tokenize(text) if tokens is None else tokens
    out = Safety()
    seen: set[tuple[str, int]] = set()
    for rule in lex.p0:
        for phrase in rule.phrases:
            for sp in _all_spans(tokens, phrase):
                if (rule.id, sp[0]) in seen:
                    continue
                seen.add((rule.id, sp[0]))
                a, b = _tok_index(tokens, *sp)
                ctx, marker = context_of(text, tokens, a, b, phrase)
                out.hits.append(Hit(rule.id, rule.label_en, rule.label_hi, list(rule.extra['contacts']),
                                    rule.extra.get('category_hint'), text[sp[0]:sp[1]], ctx, marker, sp[0], sp[1],
                                    rule.extra.get('risk_en', rule.label_en), rule.extra.get('risk_hi', rule.label_hi)))
    out.hits.sort(key=lambda h: h.start)
    for rule in lex.hazards:
        for phrase in rule.phrases:
            sp = find_phrase(tokens, phrase)
            if sp:
                out.hazards.append({'rule': rule.id, 'label_en': rule.label_en, 'label_hi': rule.label_hi,
                                    'quote': text[sp[0]:sp[1]], 'start': sp[0], 'end': sp[1]})
                break
    # people next to a hazard or a risk: same sentence, or the next one
    anchors = [(h['start'], h['end']) for h in out.hazards] + [(h.start, h.end) for h in out.hits if h.context != 'current']
    for s, e in anchors:
        a, b = _tok_index(tokens, s, e)
        lo, hi = _sentence(text, tokens, a, b, extra_after=1, extra_before=1)
        sp = _find(tokens, PEOPLE_NEAR, lo, hi)
        if sp:
            out.people = text[sp[0]:sp[1]]
            break
    if not out.current:
        for h in out.hits:
            if h.context in ('past', 'denied'):
                a, b = _tok_index(tokens, h.start, h.end)
                hint = _now_hint(text, tokens, a, b)
                if hint:
                    out.now_hint = hint
                    break
    return out

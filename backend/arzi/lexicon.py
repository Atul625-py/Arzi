"""Loads the rule files in data/ and answers keyword questions over tokenized text."""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import yaml

from .config import DATA_DIR
from .text import Phrase, Token, compile_phrase, find_phrase


@dataclass
class SubCategory:
    id: str
    label_en: str
    label_hi: str
    ask_en: str
    ask_hi: str
    phrases: list[Phrase]
    individual: bool = False     # one person's own case (their pension): never merged with other people's


@dataclass
class Category:
    id: str
    label_en: str
    label_hi: str
    essential: bool
    long_after_days: float
    keywords: list[tuple[Phrase, float]]
    subcategories: list[SubCategory]

    def sub(self, sub_id: str | None) -> SubCategory | None:
        return next((s for s in self.subcategories if s.id == sub_id), None)

    @property
    def default_sub(self) -> SubCategory:
        return self.subcategories[-1]


@dataclass
class RuleSet:
    id: str
    label_en: str
    label_hi: str
    phrases: list[Phrase]
    extra: dict = field(default_factory=dict)


# People affected and vulnerability signals (Hindi, Hinglish, English)
SCALE_PHRASES = {
    'neighbourhood': ["poora mohalla", "pura mohalla", "पूरा मोहल्ला", "पूरे मोहल्ले", "poori gali", "puri gali", "पूरी गली",
                      "poore ilake", "pure ilake", "पूरे इलाके", "पूरा इलाका", "whole area", "entire area", "puri colony",
                      "poori colony", "पूरी कॉलोनी", "whole colony", "poora gaon", "pura gaon", "पूरा गांव", "पूरे गांव",
                      "पूरा गाँव", "पूरे गाँव", "whole village", "sare mohalle", "सारे मोहल्ले", "whole sector"],
    'several_households': ["kai ghar*", "कई घर*", "sabhi ghar*", "सभी घर*", "many houses", "several houses", "many homes",
                           "kai parivar*", "कई परिवार*", "sab log*", "सब लोग*", "kai log*", "कई लोग*", "many people",
                           "many residents", "all residents", "residents", "kai gharon", "कई घरों", "pados", "पड़ोस",
                           "several families", "many families", "kai mohall*", "कई मोहल्ल*", "many houses"],
    'individual': ["mere ghar", "मेरे घर", "hamare ghar", "हमारे घर", "my house", "my home", "our house"],
}
VULNERABLE_PHRASES = {
    'elderly': ["buzurg*", "बुजुर्ग*", "budhe", "budhi", "बूढ़े", "बूढ़ी", "vridh*", "वृद्ध*", "elderly", "old people",
                "old person", "senior citizen*", "dada", "dadi", "दादा", "दादी"],
    'children': ["bachch*", "बच्च*", "children", "kids", "child", "shishu", "शिशु", "navjaat", "नवजात", "infant*", "school",
                 "स्कूल", "vidyalay", "विद्यालय"],
    'disability': ["divyang*", "दिव्यांग*", "viklang*", "विकलांग*", "disabled", "disability", "wheelchair", "handicap*"],
    'pregnant': ["garbhvati", "गर्भवती", "pregnant"],
    'sick': ["beemar", "bimar", "बीमार", "sick", "ill", "mareez", "mariz", "मरीज", "मरीज़", "bukhar", "बुखार", "fever"],
}
# The kind of road decides who owns it (routing.yaml). First match wins, most specific first.
ROAD_TYPE_PHRASES = {
    'national_highway': ["national highway", "rashtriya rajmarg", "राष्ट्रीय राजमार्ग", "nh", "एनएच", "kisan path",
                         "किसान पथ"],
    'state_highway': ["state highway", "rajya rajmarg", "राज्य राजमार्ग", "स्टेट हाईवे"],
    'highway': ["highway", "हाईवे", "हाइवे", "rajmarg", "राजमार्ग"],
    'village_road': ["gaon ki sadak", "गाँव की सड़क", "गांव की सड़क", "gaon ki road", "gaon ka rasta", "village road",
                     "road to the village", "sampark marg", "संपर्क मार्ग", "link road", "लिंक रोड", "gaon tak"],
    'main_road': ["main road", "मेन रोड", "mukhya sadak", "मुख्य सड़क", "mukhya marg", "मुख्य मार्ग", "badi sadak",
                  "बड़ी सड़क"],
    'lane': ["gali", "गली", "galiyon", "गलियों", "colony ki sadak", "कॉलोनी की सड़क", "colony road", "colony ki road",
             "mohalle ki sadak", "मोहल्ले की सड़क", "andar ki sadak", "अंदर की सड़क", "kharanja", "खड़ंजा", "lane",
             "internal road"],
}
# words that make a personal-case complaint (a pension) a shared problem: a camp not held, everyone's pension
COLLECTIVE_PHRASES = ["camp", "कैंप", "shivir", "शिविर", "sabhi log*", "सभी लोग*", "sab log*", "सब लोग*", "kai log*",
                      "कई लोग*", "logon ki", "लोगों की", "logon ka", "लोगों का", "sabki", "सबकी", "sabka", "सबका",
                      "everyone", "many people", "all pensioners", "pensioners", "पेंशनधारी", "laabharthi", "लाभार्थी",
                      "beneficiaries", "poore gaon", "पूरे गाँव", "पूरे गांव", "whole village"]
NUMBER_WORDS = {'ek': 1, 'do': 2, 'teen': 3, 'tin': 3, 'char': 4, 'chaar': 4, 'panch': 5, 'paanch': 5, 'chhah': 6,
                'chhe': 6, 'che': 6, 'saat': 7, 'sat': 7, 'aath': 8, 'nau': 9, 'das': 10, 'pandrah': 15, 'bees': 20,
                'tees': 30, 'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8,
                'nine': 9, 'ten': 10, 'एक': 1, 'दो': 2, 'तीन': 3, 'चार': 4, 'पांच': 5, 'पाँच': 5, 'छह': 6, 'छः': 6,
                'सात': 7, 'आठ': 8, 'नौ': 9, 'दस': 10, 'पंद्रह': 15, 'बीस': 20, 'तीस': 30, 'kai': 3, 'कई': 3,
                'several': 3, 'few': 2}
UNIT_DAYS = {'din': 1, 'dino': 1, 'dinon': 1, 'day': 1, 'days': 1, 'दिन': 1, 'दिनों': 1, 'hafte': 7, 'hafta': 7,
             'haftey': 7, 'week': 7, 'weeks': 7, 'हफ्ते': 7, 'हफ़्ते': 7, 'हफ्ता': 7, 'हफ़्ता': 7, 'सप्ताह': 7,
             'mahina': 30, 'mahine': 30, 'mahino': 30, 'month': 30, 'months': 30, 'महीना': 30, 'महीने': 30,
             'महीनों': 30, 'saal': 365, 'sal': 365, 'year': 365, 'years': 365, 'साल': 365, 'वर्ष': 365,
             'ghanta': 1 / 24, 'ghante': 1 / 24, 'hour': 1 / 24, 'hours': 1 / 24, 'घंटा': 1 / 24, 'घंटे': 1 / 24}
RELATIVE_DAYS = {'kal raat se': 1, 'कल रात से': 1, 'since last night': 1, 'since yesterday': 1, 'for a week': 7,
                 'a week': 7, 'a fortnight': 14, 'for a month': 30, 'a month': 30, 'mahino se': 60, 'mahinon se': 60,
                 'महीनों से': 60, 'hafton se': 14, 'हफ़्तों से': 14, 'हफ्तों से': 14, 'for months': 60, 'for weeks': 14,
                 'kal se': 1, 'कल से': 1, 'parso se': 2, 'parson se': 2, 'परसों से': 2, 'subah se': 0.25,
                 'सुबह से': 0.25, 'since morning': 0.25, 'raat se': 0.5, 'रात से': 0.5}


class Lexicon:
    def __init__(self, data_dir=DATA_DIR):
        cats = yaml.safe_load((data_dir / 'categories.yaml').read_text(encoding='utf-8'))
        self.categories: dict[str, Category] = {}
        for cid, c in cats.items():
            subs = [SubCategory(sid, s['label_en'], s['label_hi'], s['ask_en'], s['ask_hi'],
                                [compile_phrase(p) for p in s['phrases']], bool(s.get('individual')))
                    for sid, s in c['subcategories'].items()]
            kws = [(compile_phrase(k[0]), float(k[1])) for k in c['keywords']]
            self.categories[cid] = Category(cid, c['label_en'], c['label_hi'], bool(c.get('essential')),
                                            float(c.get('long_after_days', 7)), kws, subs)
        em = yaml.safe_load((data_dir / 'emergency.yaml').read_text(encoding='utf-8'))
        self.contacts: dict = {str(k): v for k, v in em['contacts'].items()}
        self.p0 = [RuleSet(k, v['label_en'], v['label_hi'], [compile_phrase(p) for p in v['phrases']],
                           {'contacts': [str(c) for c in v['contacts']], 'category_hint': v.get('category_hint'),
                            'risk_en': v.get('risk_en', v['label_en']), 'risk_hi': v.get('risk_hi', v['label_hi'])})
                   for k, v in em['p0'].items()]
        self.hazards = [RuleSet(k, v['label_en'], v.get('label_hi', v['label_en']), [compile_phrase(p) for p in v['phrases']])
                        for k, v in em['p1_hazards'].items()]
        sc = yaml.safe_load((data_dir / 'scope.yaml').read_text(encoding='utf-8'))
        self.scope_explicit = [self._scope(k, v) for k, v in sc['explicit'].items()]
        self.scope_weak = [self._scope(k, v) for k, v in sc['weak'].items()]
        self.scale = {k: [compile_phrase(p) for p in v] for k, v in SCALE_PHRASES.items()}
        self.vulnerable = {k: [compile_phrase(p) for p in v] for k, v in VULNERABLE_PHRASES.items()}
        self.relative_days = [(compile_phrase(k), v) for k, v in RELATIVE_DAYS.items()]
        self.road_types = {k: [compile_phrase(p) for p in v] for k, v in ROAD_TYPE_PHRASES.items()}
        self.collective = [compile_phrase(p) for p in COLLECTIVE_PHRASES]

    def emergency_label(self, etype: str | None, hindi: bool = False) -> str:
        """Name of an emergency type for screens ("Fire", "आग"); used when the complaint has no department
        category, so the officer and the citizen never see "problem not clear" for a fire."""
        r = next((r for r in self.p0 if r.id == etype), None)
        if r:
            return r.label_hi if hindi else r.label_en
        if etype == 'ai_flagged':
            return 'संभावित आपात स्थिति' if hindi else 'Possible emergency'
        if etype == 'citizen_reported':
            return 'नागरिक ने बताया: अभी ख़तरा' if hindi else 'Danger reported by the citizen'
        return 'आपात स्थिति' if hindi else 'Emergency'

    @staticmethod
    def _scope(k, v) -> RuleSet:
        return RuleSet(k, v['label_en'], v.get('channel_hi', ''), [compile_phrase(p) for p in v['phrases']],
                       {'channel_en': v['channel_en'], 'channel_hi': v['channel_hi'], 'url': v.get('url')})

    def scope_info(self, case_type: str) -> RuleSet | None:
        return next((r for r in self.scope_explicit + self.scope_weak if r.id == case_type), None)

    # ---------------------------------------------------------------- queries
    @staticmethod
    def first(tokens: list[Token], phrases: list[Phrase], lo=0, hi=None):
        for p in phrases:
            span = find_phrase(tokens, p, lo=lo, hi=hi)
            if span:
                return span, p
        return None

    def score_categories(self, tokens: list[Token], lo=0, hi=None) -> dict[str, tuple[float, list]]:
        out = {}
        for cid, cat in self.categories.items():
            score, spans, used = 0.0, [], set()
            for phrase, w in sorted(cat.keywords, key=lambda kw: -len(kw[0].parts)):
                span = find_phrase(tokens, phrase, lo=lo, hi=hi)
                # a word inside a longer phrase that already counted does not count again
                if span and not any(a <= span[0] and span[1] <= b for a, b in used):
                    used.add(span)
                    score += w
                    spans.append(span)
            if score:
                out[cid] = (score, spans)
        return out

    def subcategory(self, cid: str, tokens, lo=0, hi=None):
        cat = self.categories[cid]
        for sub in cat.subcategories:
            hit = self.first(tokens, sub.phrases, lo, hi)
            if hit:
                return sub, hit[0]
        return cat.default_sub, None

    def p0_hits(self, tokens, lo=0, hi=None) -> list[tuple[RuleSet, tuple]]:
        out = []
        for r in self.p0:
            hit = self.first(tokens, r.phrases, lo, hi)
            if hit:
                out.append((r, hit[0]))
        return out

    def hazard_hits(self, tokens, lo=0, hi=None) -> list[tuple[RuleSet, tuple]]:
        out = []
        for r in self.hazards:
            hit = self.first(tokens, r.phrases, lo, hi)
            if hit:
                out.append((r, hit[0]))
        return out

    def scope_hit(self, tokens, weak: bool):
        for r in (self.scope_weak if weak else self.scope_explicit):
            hit = self.first(tokens, r.phrases)
            if hit:
                return r, hit[0]
        return None

    def scale_of(self, tokens, lo=0, hi=None):
        for level in ('neighbourhood', 'several_households', 'individual'):
            hit = self.first(tokens, self.scale[level], lo, hi)
            if hit:
                return level, hit[0]
        return 'unknown', None

    def road_type_of(self, tokens, lo=0, hi=None):
        """('national_highway' | 'state_highway' | 'highway' | 'village_road' | 'main_road' | 'lane', span) or (None, None)."""
        for kind, phrases in self.road_types.items():
            hit = self.first(tokens, phrases, lo, hi)
            if hit:
                return kind, hit[0]
        return None, None

    def is_individual(self, category: str | None, subcategory: str | None) -> bool:
        c = self.categories.get(category) if category else None
        s = c.sub(subcategory) if c else None
        return bool(s and s.individual)

    def collective_hit(self, tokens):
        return self.first(tokens, self.collective)

    def vulnerable_of(self, tokens, lo=0, hi=None) -> list[tuple[str, tuple]]:
        out = []
        for group, phrases in self.vulnerable.items():
            hit = self.first(tokens, phrases, lo, hi)
            if hit:
                out.append((group, hit[0]))
        return out

    def duration_of(self, tokens: list[Token], lo=0, hi=None):
        """Return (days, span) for phrases like '4 din', 'चार दिन', 'do hafte', 'kal se'."""
        hi = len(tokens) if hi is None else hi
        num_words = {self._fold(k): v for k, v in NUMBER_WORDS.items()}
        units = {self._fold(k): v for k, v in UNIT_DAYS.items()}
        for i in range(lo, hi):
            t = tokens[i].folded
            n = float(t) if t.isdigit() else num_words.get(t)
            if n is None:
                continue
            for j in (i + 1, i + 2):
                if j < hi and tokens[j].folded in units:
                    return n * units[tokens[j].folded], (tokens[i].start, tokens[j].end)
        for phrase, days in self.relative_days:
            span = find_phrase(tokens, phrase, max_gap=0, lo=lo, hi=hi)
            if span:
                return days, span
        return None, None

    @staticmethod
    def _fold(s: str) -> str:
        from .text import fold_token
        return fold_token(s)

    def prompt_catalogue(self) -> str:
        lines = []
        for cid, c in self.categories.items():
            subs = ', '.join(s.id for s in c.subcategories)
            lines.append(f'- {cid}: {c.label_en}. Subcategories: {subs}.')
        return '\n'.join(lines)


@lru_cache(maxsize=1)
def get_lexicon() -> Lexicon:
    return Lexicon()

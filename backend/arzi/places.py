"""Resolve a place mention (or GPS point) to a gazetteer entry: name, urban or rural, coordinates.

Matching works in both scripts: 'गोमती नगर', 'Gomti Nagar' and 'gomtinagar' find the same entry.
The most specific match wins (a sector beats its locality, a locality beats the city)."""
from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from functools import lru_cache

from rapidfuzz import fuzz

from .config import DATA_DIR
from .schemas import PlaceMatch
from .text import fold_text, is_devanagari, tokenize

SPECIFICITY = {'sector': 5, 'village': 5, 'locality': 4, 'town': 3, 'block': 2, 'city': 1}
SCORE_FACTOR = {'sector': 1.0, 'village': 1.0, 'locality': 1.0, 'town': 0.9, 'block': 0.8, 'city': 0.4}
RURAL_CUES = {'gaon', 'gav', 'gram', 'village', 'गांव', 'गाव', 'ग्राम', 'ब्लॉक', 'block', 'panchayat', 'पंचायत'}


@dataclass
class Place:
    id: str
    name_en: str
    name_hi: str
    aliases: list[str]
    kind: str
    parent: str | None
    area_type: str
    district: str
    block: str | None
    lat: float | None
    lon: float | None
    lgd_code: str | None
    source: str
    demo: bool


def haversine_km(a_lat, a_lon, b_lat, b_lon) -> float:
    r = 6371.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


class Gazetteer:
    def __init__(self, path=DATA_DIR / 'gazetteer_lucknow.csv', extra=DATA_DIR / 'gazetteer_lgd.csv'):
        """path is the hand-made gazetteer. extra, if the file exists, holds villages imported from LGD
        (python -m arzi.lgd); a hand-made row always wins over an imported one with the same id."""
        self.places: dict[str, Place] = {}
        for p in (path, extra):
            if p is None or (p is extra and not p.exists()):
                continue
            with open(p, encoding='utf-8') as f:
                for r in csv.DictReader(f):
                    if r['id'] in self.places:
                        continue
                    self.places[r['id']] = Place(
                        r['id'], r['name_en'], r['name_hi'], [a for a in r['aliases'].split('|') if a], r['kind'],
                        r['parent'] or None, r['area_type'], r['district'], r['block'] or None,
                        float(r['lat']) if r['lat'] else None, float(r['lon']) if r['lon'] else None,
                        r['lgd_code'] or None, r['source'], r['demo'] == '1')
        self.index: list[tuple[str, int, Place]] = []   # (folded alias, n_tokens, place)
        for p in self.places.values():
            for a in set(p.aliases + [p.name_en, p.name_hi]):
                fa = fold_text(a)
                if fa:
                    self.index.append((fa, len(fa.split()), p))

    def display_name(self, p: Place, hindi=False) -> str:
        name = (p.name_hi or p.name_en) if hindi else p.name_en   # imported villages may lack a Hindi name
        if p.parent and p.kind in ('sector', 'village') and p.parent in self.places:
            parent = self.places[p.parent]
            return f"{name}, {(parent.name_hi or parent.name_en) if hindi else parent.name_en}"
        return name

    def to_match(self, p: Place | None, query: str, score: float) -> PlaceMatch:
        if p is None:
            return PlaceMatch(query=query, score=0.0)
        parent = self.places.get(p.parent).name_en if p.parent in self.places else None
        return PlaceMatch(query=query, name=self.display_name(p), name_hi=self.display_name(p, hindi=True),
                          kind=p.kind, parent=parent, area_type=p.area_type,
                          district=p.district, lgd_code=p.lgd_code, lat=p.lat, lon=p.lon,
                          score=round(score * SCORE_FACTOR.get(p.kind, 0.8), 3))

    def search(self, text: str, min_ratio: float = 88.0) -> tuple[PlaceMatch, tuple[int, int] | None]:
        """Find the most specific place named anywhere in text. Returns (match, char span)."""
        toks = tokenize(text)
        folded = [t.folded for t in toks]
        rural = any(f in RURAL_CUES for f in folded)
        best = None   # (rank tuple, place, ratio, span)
        for n in (4, 3, 2, 1):
            for i in range(0, len(toks) - n + 1):
                window = ' '.join(folded[i:i + n])
                if len(window) < 3:
                    continue
                dev = is_devanagari(window[0])
                lw = len(window)
                for alias, an, p in self.index:
                    if abs(an - n) > 1 or is_devanagari(alias[0]) != dev:
                        continue
                    la = len(alias)
                    # ratio <= 2*min/(la+lw), so lengths this far apart can never reach min_ratio
                    if 2 * min(la, lw) * 100 < min_ratio * (la + lw):
                        continue
                    r = fuzz.ratio(window, alias, score_cutoff=min_ratio)
                    if r < min_ratio:
                        continue
                    if n == 1 and len(window) < 5 and r < 100:
                        continue
                    if r < 100 and p.id.startswith('lgd_'):
                        continue      # (v0.6) villages imported from LGD match only exactly: 600 names, not checked by hand
                    rural_bonus = 1 if rural and p.area_type == 'rural' else 0
                    rank = (SPECIFICITY.get(p.kind, 1) + rural_bonus, r, n)
                    if best is None or rank > best[0]:
                        best = (rank, p, r / 100.0, (toks[i].start, toks[i + n - 1].end))
        if not best:
            return PlaceMatch(query=text[:80], score=0.0), None
        _, p, ratio, span = best
        return self.to_match(p, text[span[0]:span[1]], ratio), span

    def nearest(self, lat: float, lon: float, max_km: float = 2.0) -> PlaceMatch:
        cands = [(haversine_km(lat, lon, p.lat, p.lon), p) for p in self.places.values()
                 if p.lat is not None and p.kind in ('sector', 'locality', 'village')]
        if not cands:
            return PlaceMatch(query=f'{lat},{lon}', score=0.0)
        d, p = min(cands, key=lambda x: x[0])
        if d > max_km:
            return PlaceMatch(query=f'{lat},{lon}', score=0.0)
        m = self.to_match(p, f'GPS {lat:.4f},{lon:.4f}', 0.9)
        m.lat, m.lon = lat, lon
        return m

    def resolve(self, text: str, place_text: str | None = None, lat: float | None = None,
                lon: float | None = None) -> tuple[PlaceMatch, tuple[int, int] | None]:
        """Best place from (1) the model's place_text, (2) the whole complaint, (3) GPS."""
        cands = []
        if place_text:
            m, _ = self.search(place_text)
            if m.name:
                cands.append((m, None))
        m, span = self.search(text)
        if m.name:
            cands.append((m, span))
        if cands:
            return max(cands, key=lambda c: (SPECIFICITY.get(c[0].kind, 0), c[0].score))
        if lat is not None and lon is not None:
            return self.nearest(lat, lon), None
        return PlaceMatch(query=(place_text or '')[:80], score=0.0), None


@lru_cache(maxsize=1)
def get_gazetteer() -> Gazetteer:
    return Gazetteer()

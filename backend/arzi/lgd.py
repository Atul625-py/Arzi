"""Import villages from a Local Government Directory (LGD) file into an extra gazetteer file.

Input: the villages CSV as published by the India Data Portal ("Villages LGD Codes": columns village_name,
village_code, local_body_name, local_body_type, local_body_code, block_name, block_code, sub_district_name,
sub_district_code, district_name, district_code, state_name, state_code). Close variants of these headers
("Village Name (In English)", "Village Code", "Village Name (In Local language)", ...) are accepted too, because
a spreadsheet downloaded from lgdirectory.gov.in and saved as CSV names the same fields slightly differently.

Output: data/gazetteer_lgd.csv in the same columns as gazetteer_lucknow.csv. The hand-made gazetteer always
wins: a village whose name is already a known place is skipped, and so is a name shared by two villages in the
district (Arzi could not tell which one the citizen means). LGD has no coordinates, so imported villages are
found by name only, never by GPS; clustering then joins them by place name.

    python -m arzi.lgd path/to/villages.csv --district Lucknow
"""
from __future__ import annotations

import argparse
import csv
import re
from collections import Counter
from pathlib import Path

from rapidfuzz import fuzz

from .config import DATA_DIR
from .text import fold_text

GAZ_COLUMNS = ['id', 'name_en', 'name_hi', 'aliases', 'kind', 'parent', 'area_type', 'district', 'block',
               'lat', 'lon', 'lgd_code', 'source', 'demo']
SYNONYMS = {
    'village_name': ['village_name', 'village_name_in_english', 'village_name_english', 'name_of_village', 'village'],
    'village_name_local': ['village_name_in_local_language', 'village_name_local', 'village_name_in_local',
                           'village_name_local_language', 'local_name'],
    'village_code': ['village_code', 'village_lgd_code', 'lgd_village_code', 'village_code_lgd'],
    'block_name': ['block_name', 'development_block_name', 'block_name_in_english'],
    'sub_district_name': ['sub_district_name', 'subdistrict_name', 'sub_district_name_in_english', 'tehsil_name'],
    'district_name': ['district_name', 'district_name_in_english', 'distrcit_name'],
}
REQUIRED = ('village_name', 'village_code', 'district_name')
MIN_NAME = 5   # shorter names ("Pura", "Kher") collide with ordinary words


def _norm_header(h: str) -> str:
    return re.sub(r'_+', '_', re.sub(r'[^a-z0-9]+', '_', h.strip().lower())).strip('_')


def _columns(headers: list[str]) -> dict[str, str]:
    by_norm = {_norm_header(h): h for h in headers}
    found = {}
    for field, names in SYNONYMS.items():
        for n in names:
            if n in by_norm:
                found[field] = by_norm[n]
                break
    missing = [f for f in REQUIRED if f not in found]
    if missing:
        raise ValueError(f"LGD file is missing {', '.join(missing)}. Columns found: {', '.join(headers)}")
    return found


def _title(name: str) -> str:
    name = ' '.join(name.split())
    return name.title() if name.isupper() or name.islower() else name


def _load_curated(path: Path) -> tuple[set[str], list[dict]]:
    with open(path, encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    known = set()
    for r in rows:
        for a in r['aliases'].split('|') + [r['name_en'], r['name_hi']]:
            if a:
                known.add(fold_text(a))
    return known, rows


def _block_parent(block_name: str, curated: list[dict]) -> str:
    """Map LGD's block name to our block row ('Sarojani Nagar' ~ 'Sarojaninagar')."""
    want = re.sub(r'[^a-z]', '', block_name.lower())
    best, score = '', 0.0
    for r in curated:
        if r['kind'] != 'block':
            continue
        for cand in [r['block'], r['name_en']]:
            s = fuzz.ratio(want, re.sub(r'[^a-z]', '', (cand or '').lower()))
            if s > score:
                best, score = r['id'], s
    return best if score >= 85 else ''


def import_lgd(src: str | Path, district: str = 'Lucknow', out: str | Path | None = None,
               curated_path: str | Path | None = None) -> dict:
    src, out = Path(src), Path(out or DATA_DIR / 'gazetteer_lgd.csv')
    known, curated = _load_curated(Path(curated_path or DATA_DIR / 'gazetteer_lucknow.csv'))
    with open(src, encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        cols = _columns(reader.fieldnames or [])
        rows = [r for r in reader if (r.get(cols['district_name']) or '').strip().lower() == district.lower()]

    names = Counter(fold_text(r[cols['village_name']]) for r in rows)
    report = {'district_rows': len(rows), 'imported': 0, 'skipped_known': [], 'skipped_duplicate': [],
              'skipped_short': [], 'no_block_match': 0, 'out': str(out)}
    seen_codes, out_rows = set(), []
    for r in rows:
        raw = (r.get(cols['village_name']) or '').strip()
        code = (r.get(cols['village_code']) or '').strip()
        folded = fold_text(raw)
        if not raw or not code or code in seen_codes:
            continue
        if len(folded.replace(' ', '')) < MIN_NAME:
            report['skipped_short'].append(raw)
            continue
        if folded in known:
            report['skipped_known'].append(raw)
            continue
        if names[folded] > 1:
            report['skipped_duplicate'].append(raw)
            continue
        local = (r.get(cols.get('village_name_local', ''), '') or '').strip()
        block = (r.get(cols.get('block_name', ''), '') or '').strip()
        parent = _block_parent(block, curated) if block else ''
        if not parent:
            report['no_block_match'] += 1
        name = _title(raw)
        aliases = [name.lower()] + ([local] if local else [])
        out_rows.append({'id': f'lgd_{code}', 'name_en': name, 'name_hi': local, 'aliases': '|'.join(aliases),
                         'kind': 'village', 'parent': parent, 'area_type': 'rural', 'district': district,
                         'block': block, 'lat': '', 'lon': '', 'lgd_code': code,
                         'source': f'LGD via {src.name}', 'demo': '0'})
        seen_codes.add(code)

    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=GAZ_COLUMNS)
        w.writeheader()
        w.writerows(out_rows)
    report['imported'] = len(out_rows)
    for k in ('skipped_known', 'skipped_duplicate', 'skipped_short'):
        report[k] = sorted(set(report[k]))
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description='Import LGD villages into data/gazetteer_lgd.csv')
    ap.add_argument('src', help='villages CSV (India Data Portal "Villages LGD Codes", or an LGD download saved as CSV)')
    ap.add_argument('--district', default='Lucknow')
    ap.add_argument('--out', default=None)
    a = ap.parse_args()
    rep = import_lgd(a.src, a.district, a.out)
    print(f"{rep['district_rows']} villages of {a.district} in the file; imported {rep['imported']} into {rep['out']}")
    for k, label in (('skipped_known', 'already in the hand-made gazetteer'),
                     ('skipped_duplicate', 'name shared by two or more villages'),
                     ('skipped_short', f'name shorter than {MIN_NAME} letters')):
        if rep[k]:
            print(f"  skipped {len(rep[k])} ({label}): {', '.join(rep[k][:12])}{' ...' if len(rep[k]) > 12 else ''}")
    if rep['no_block_match']:
        print(f"  {rep['no_block_match']} villages had no matching block row; they are listed without a parent")
    print('Restart the server to load them. Imported villages have no coordinates: they match by name, not GPS.')


if __name__ == '__main__':
    main()

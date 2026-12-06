"""Look at the development split's mistakes in detail (never the test split). Run from backend/:

    python -m eval.inspect_dev data/eval/synthetic_300.jsonl

Prints missed emergencies, false alarms, priority and lane misses, and duplicate pairs that were not joined
with the reason (different category, different place, or similarity below the join threshold)."""
from __future__ import annotations

import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from arzi.config import Settings  # noqa: E402
from arzi.service import ArziService, Conflict  # noqa: E402
from arzi.store import Item  # noqa: E402

from eval.eval import assign_split  # noqa: E402


def main(path: str):
    rows = [json.loads(l) for l in Path(path).read_text(encoding='utf-8').splitlines() if l.strip()]
    rows = [r for r in rows if assign_split(r) == 'dev']
    s = Settings()
    s.db_url = f'sqlite:///{tempfile.mkdtemp()}/inspect.db'
    svc = ArziService(s)
    preds = []
    for r in rows:
        d = svc.create_draft(r['text'], synthetic=True)
        first = d['complaint']['issues'][0]
        issue = None
        if not d.get('ticket_no'):
            try:
                issue = svc.confirm_draft(d['draft_id'])['items'][0]['issue_id']
            except Conflict:
                pass
        preds.append({'cat': first['extraction']['category'], 'sub': first['extraction']['subcategory'],
                      'pri': first['triage']['priority'], 'lane': d['complaint']['lane'], 'place': first['place']['name'],
                      'reasons': first['triage']['reasons'], 'issue': issue, 'n_issues': len(d['complaint']['issues'])})

    print('\n== Missed emergencies (label P0, predicted otherwise)')
    for r, p in zip(rows, preds):
        if r['priority'] == 'P0' and p['pri'] != 'P0':
            print(f"  [{r['id']}] {r['text']}  -> {p['pri']} {p['lane']} {p['cat']}")
    print('\n== False alarms (predicted P0, label otherwise)')
    for r, p in zip(rows, preds):
        if p['pri'] == 'P0' and r['priority'] != 'P0':
            print(f"  [{r['id']}] {r['text']}  -> {p['reasons']}")
    print('\n== Priority misses on P1 labels (predicted P2 or lower)')
    for r, p in zip(rows, preds):
        if r['priority'] == 'P1' and p['pri'] not in ('P0', 'P1'):
            print(f"  [{r['id']}] {r['text']}  -> {p['pri']} {p['reasons']}")
    print('\n== Over-raised (label P2, predicted P1)')
    for r, p in zip(rows, preds):
        if r['priority'] == 'P2' and p['pri'] == 'P1':
            print(f"  [{r['id']}] {r['text']}  -> {p['reasons']}")
    print('\n== Category misses')
    for r, p in zip(rows, preds):
        if (r['category'] or None) != p['cat']:
            print(f"  [{r['id']}] {r['text']}  label {r['category']}/{r['subcategory']} got {p['cat']}/{p['sub']} place {p['place']}")
    print('\n== Place misses (labelled place, nothing or another kind found)')
    for r, p in zip(rows, preds):
        if r['place'] and not r['place'].startswith('unk:') and not p['place']:
            print(f"  [{r['id']}] {r['text']}  label {r['place']}")
    print('\n== Lanes: label -> predicted')
    print('  ', Counter((r['expected_lane'], p['lane']) for r, p in zip(rows, preds)).most_common())

    print('\n== Duplicate pairs not joined')
    with svc.Session() as db:
        by_issue = {}
        for it in db.query(Item).all():
            by_issue.setdefault(it.issue_id, []).append(it)
    reasons = Counter()
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            if rows[i]['cluster_id'] != rows[j]['cluster_id']:
                continue
            pi, pj = preds[i], preds[j]
            if pi['issue'] and pi['issue'] == pj['issue']:
                continue
            if pi['cat'] != pj['cat'] or pi['sub'] != pj['sub']:
                why = f"type {pi['cat']}/{pi['sub']} vs {pj['cat']}/{pj['sub']}"
                reasons['different type'] += 1
            elif pi['place'] != pj['place']:
                why = f"place {pi['place']} vs {pj['place']}"
                reasons['different place'] += 1
            elif not pi['issue'] or not pj['issue']:
                why = 'one was not filed into an issue (review or clarify)'
                reasons['not routed'] += 1
            else:
                why = 'similarity below the join threshold'
                reasons['similarity'] += 1
            print(f"  {rows[i]['cluster_id']}: [{rows[i]['id']}] vs [{rows[j]['id']}] {why}")
    print('  reasons', reasons.most_common())


if __name__ == '__main__':
    main(sys.argv[1])

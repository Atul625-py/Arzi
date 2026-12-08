"""Evaluate Arzi on a labelled JSONL file. Run from backend/:

    python -m eval.eval data/eval/sample_demo_labelled.jsonl
    python -m eval.eval data/eval/synthetic_300.jsonl --split test

Each line: {"id", "text", "category", "subcategory", "office_id", "priority", "cluster_id",
            "expected_lane"?, "split"? ("dev" | "test")}
Rows without "split" are assigned by cluster_id (about 70% dev / 30% test), so paraphrases of one
problem never sit on both sides. Tune prompts and thresholds on dev only; report test."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import zlib
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from arzi.config import Settings  # noqa: E402
from arzi.service import ArziService, Conflict  # noqa: E402

URGENT = {'P0', 'P1'}


def assign_split(row: dict) -> str:
    if row.get('split'):
        return row['split']
    key = str(row.get('cluster_id') or row.get('id'))
    return 'test' if zlib.crc32(key.encode()) % 10 < 3 else 'dev'


def macro_f1(pairs: list[tuple[str, str]]) -> float:
    labels = {g for g, _ in pairs}
    f1s = []
    for lab in labels:
        tp = sum(1 for g, p in pairs if g == lab and p == lab)
        fp = sum(1 for g, p in pairs if g != lab and p == lab)
        fn = sum(1 for g, p in pairs if g == lab and p != lab)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1s.append(2 * prec * rec / (prec + rec) if prec + rec else 0.0)
    return sum(f1s) / len(f1s) if f1s else 0.0


def run(path: str, split: str | None, settings: Settings, on_row=None) -> dict:
    rows = [json.loads(l) for l in Path(path).read_text(encoding='utf-8').splitlines() if l.strip()]
    rows = [r for r in rows if 'text' in r]
    if split:
        rows = [r for r in rows if assign_split(r) == split]
    tmp = tempfile.mkdtemp(prefix='arzi_eval_')
    settings.db_url = f'sqlite:///{tmp}/eval.db'
    svc = ArziService(settings)
    preds = []
    for k, r in enumerate(rows):
        d = svc.create_draft(r['text'], synthetic=True)
        if on_row:          # progress (make tune shows it while the first pass calls the API)
            on_row(k + 1, len(rows), svc.engine.llm.stats)
        c = d['complaint']
        first = c['issues'][0]
        p = {'id': r.get('id'), 'lane': c['lane'], 'case_type': c['case_type'], 'source': c['extraction_source'],
             'category': first['extraction']['category'], 'subcategory': first['extraction']['subcategory'],
             'priority': first['triage']['priority'], 'auto': first['route']['auto'],
             'office': (first['route']['chosen'] or {}).get('office_id'),
             'top3': [o['office_id'] for o in first['route']['top3']], 'issue_id': None}
        if not d.get('ticket_no'):
            try:
                ack = svc.confirm_draft(d['draft_id'])
                p['issue_id'] = ack['items'][0]['issue_id']
            except Conflict:
                pass
        else:
            with svc.Session() as db:
                from arzi.store import Complaint
                cc = db.query(Complaint).filter_by(ticket_no=d['ticket_no']).one()
                p['issue_id'] = cc.items[0].issue_id if cc.items else None
        preds.append(p)

    n = len(rows)
    cat_pairs = [(r['category'] or 'none', p['category'] or 'none') for r, p in zip(rows, preds)]
    with_office = [(r, p) for r, p in zip(rows, preds) if r.get('office_id')]
    auto = [(r, p) for r, p in with_office if p['auto']]
    urgent = [(r, p) for r, p in zip(rows, preds) if r.get('priority') in URGENT]
    p0 = [(r, p) for r, p in zip(rows, preds) if r.get('priority') == 'P0']
    p0_pred = [(r, p) for r, p in zip(rows, preds) if p['priority'] == 'P0']
    lanes = [(r, p) for r, p in zip(rows, preds) if r.get('expected_lane')]

    tp = fp = fn = 0
    for i in range(n):
        for j in range(i + 1, n):
            ci, cj = rows[i].get('cluster_id'), rows[j].get('cluster_id')
            pi, pj = preds[i]['issue_id'], preds[j]['issue_id']
            same_l = ci is not None and ci == cj
            same_p = pi is not None and pi == pj
            tp += same_l and same_p
            fp += same_p and not same_l
            fn += same_l and not same_p

    def pct(a, b):
        return round(100 * a / b, 1) if b else None

    m = {
        'rows': n, 'split': split or 'all', 'extractor': Counter(p['source'] for p in preds).most_common(),
        'embedder': svc.engine.embedder.name,
        'category_accuracy_pct': pct(sum(g == q for g, q in cat_pairs), n),
        'category_macro_f1': round(macro_f1(cat_pairs), 3),
        'routing_top1_pct': pct(sum((p['office'] or (p['top3'] or [None])[0]) == r['office_id'] for r, p in with_office), len(with_office)),
        'routing_top3_pct': pct(sum(r['office_id'] in ([p['office']] if p['office'] else []) + p['top3'] for r, p in with_office), len(with_office)),
        'auto_routed_pct': pct(len(auto), len(with_office)),
        'auto_routed_accuracy_pct': pct(sum(p['office'] == r['office_id'] for r, p in auto), len(auto)),
        'human_review_pct': pct(sum(p['lane'] in ('review', 'clarify') or not p['auto'] for p in preds), n),
        'urgent_recall_pct': pct(sum(p['priority'] in URGENT for _, p in urgent), len(urgent)),
        'p0_recall_pct': pct(sum(p['priority'] == 'P0' for _, p in p0), len(p0)),
        'p0_false_alarms': sum(1 for r, _ in p0_pred if r.get('priority') != 'P0'),
        'lane_accuracy_pct': pct(sum(p['lane'] == r['expected_lane'] or (r['expected_lane'] == 'review' and p['lane'] in ('review', 'clarify')) for r, p in lanes), len(lanes)),
        'duplicate_precision_pct': pct(tp, tp + fp), 'duplicate_recall_pct': pct(tp, tp + fn),
        'llm_usage': svc.engine.llm.stats,
    }
    errors = [{'id': r.get('id'), 'text': r['text'][:90], 'label': f"{r.get('category')}/{r.get('office_id')}",
               'pred': f"{p['category']}/{p['office'] or (p['top3'] or ['-'])[0]}", 'lane': p['lane']}
              for r, p in zip(rows, preds) if r.get('office_id') and (p['office'] or (p['top3'] or [None])[0]) != r['office_id']]
    return {'metrics': m, 'routing_errors': errors}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('path')
    ap.add_argument('--split', choices=['dev', 'test'])
    ap.add_argument('--out', default=None)
    a = ap.parse_args()
    res = run(a.path, a.split, Settings())
    m = res['metrics']
    print(f"\nArzi evaluation on {a.path} ({m['split']}, {m['rows']} complaints; extractor {m['extractor']}, embedder {m['embedder']})\n")
    print('| Metric | Value |\n|---|---|')
    for k, label in [('category_accuracy_pct', 'Category accuracy (%)'), ('category_macro_f1', 'Category macro-F1'),
                     ('routing_top1_pct', 'Routing top-1 (%)'), ('routing_top3_pct', 'Routing top-3 (%)'),
                     ('auto_routed_pct', 'Auto-routed (%)'), ('auto_routed_accuracy_pct', 'Accuracy of auto-routed (%)'),
                     ('human_review_pct', 'Sent to a person (%)'), ('urgent_recall_pct', 'Urgent (P0/P1) recall (%)'),
                     ('p0_recall_pct', 'Emergency (P0) recall (%)'), ('p0_false_alarms', 'Emergency false alarms'),
                     ('lane_accuracy_pct', 'Lane accuracy (%)'), ('duplicate_precision_pct', 'Duplicate precision (%)'),
                     ('duplicate_recall_pct', 'Duplicate recall (%)')]:
        print(f'| {label} | {m[k] if m[k] is not None else "n/a"} |')
    if res['routing_errors']:
        print('\nRouting errors to study:')
        for e in res['routing_errors'][:15]:
            print(f"  - [{e['id']}] {e['text']} | label {e['label']} | got {e['pred']} ({e['lane']})")
    out = a.out or f"eval/results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'\nSaved {out}')


if __name__ == '__main__':
    main()

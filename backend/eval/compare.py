"""Compare Arzi v0.5 with simple methods and with v0.4.2 on the same labelled complaints. Run from backend/:

    python -m eval.compare data/eval/synthetic_300.jsonl --split test
    python -m eval.compare data/eval/challenge_v05.jsonl
    python -m eval.compare path/to/fresh.jsonl            # a set written by someone who has not seen the rules

Systems, all on the same complaints:
  keyword lookup  problem type = the category with the most keyword hits; office = the routing table's first office
                  for that type and area (no subcategory, no facts); sends everything; any danger word = emergency
  kNN alone       problem type = the vote of similar labelled complaints; office as above; sends everything;
                  it has no safety rules, so it catches no emergencies
  Arzi v0.4.2     the pre-hackathon code, through its own eval script. Put it next to the repository once:
                  git worktree add ../arzi-v042-baseline v0.4.2-pre-hackathon   (or pass --v042 PATH)
  Arzi v0.5       this code, through eval/eval.py
  AI alone        only when an OpenAI key is set (not run otherwise)

Rows with no office label (emergencies no department covers, redirects) count only for emergencies and lanes."""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from arzi.config import Settings  # noqa: E402
from arzi.pii import mask  # noqa: E402
from arzi.service import ArziService  # noqa: E402
from arzi.text import tokenize  # noqa: E402
from eval.eval import assign_split, run as run_v05  # noqa: E402

BASELINE = Path(__file__).resolve().parents[3] / 'arzi-v042-baseline' / 'backend'


def load(path: str, split: str | None) -> list[dict]:
    rows = [json.loads(l) for l in Path(path).read_text(encoding='utf-8').splitlines() if l.strip()]
    rows = [r for r in rows if 'text' in r]
    return [r for r in rows if not split or assign_split(r) == split]


LANES = {'route', 'clarify', 'review', 'split', 'redirect', 'emergency'}


def check_rows(rows: list[dict]) -> list[str]:
    """Problems in a labelled file (for a fresh set written by someone else): unknown labels make scores wrong."""
    from arzi.lexicon import get_lexicon
    from arzi.routing import get_router
    cats, offices = get_lexicon().categories, get_router().offices
    out = []
    for i, r in enumerate(rows, 1):
        rid = r.get('id') or f'line {i}'
        for k in ('text', 'priority', 'expected_lane', 'cluster_id'):
            if not r.get(k):
                out.append(f'{rid}: no {k}')
        if r.get('category') and r['category'] not in cats:
            out.append(f"{rid}: unknown category {r['category']!r}")
        elif r.get('category') and r.get('subcategory') and not cats[r['category']].sub(r['subcategory']):
            out.append(f"{rid}: unknown subcategory {r['subcategory']!r} for {r['category']}")
        if r.get('office_id') and r['office_id'] not in offices:
            out.append(f"{rid}: unknown office {r['office_id']!r}")
        if r.get('priority') and r['priority'] not in ('P0', 'P1', 'P2', 'P3'):
            out.append(f"{rid}: priority must be P0 to P3, not {r['priority']!r}")
        if r.get('expected_lane') and r['expected_lane'] not in LANES:
            out.append(f"{rid}: expected_lane must be one of {sorted(LANES)}, not {r['expected_lane']!r}")
    return out


def fresh_service() -> ArziService:
    s = Settings()
    s.db_url = f"sqlite:///{tempfile.mkdtemp(prefix='arzi_cmp_')}/cmp.db"
    return ArziService(s)


def simple_methods(rows: list[dict]) -> dict:
    svc = fresh_service()
    lex, gaz, router, mem, st = svc.lex, svc.engine.gaz, svc.router, svc.engine.memory, svc.s
    out = {'keyword': [], 'knn': []}
    for r in rows:
        m = mask(r['text'])
        toks = tokenize(m.text)
        place, _ = gaz.resolve(m.text)
        area = place.area_type if place.area_type in ('urban', 'rural') else 'urban'
        scores = lex.score_categories(toks)
        cat = max(scores.items(), key=lambda kv: kv[1][0])[0] if scores else None
        offs, _ = router.lookup(cat, None, area)
        out['keyword'].append({'office': offs[0] if offs else None, 'p0': bool(lex.p0_hits(toks))})
        vote = mem.vote(m.text, st.knn_k, st.knn_min_sim, st.knn_power)
        offs, _ = router.lookup(vote.get('top'), None, area)
        out['knn'].append({'office': offs[0] if offs else None, 'p0': None})
    return out


def score_simple(rows: list[dict], preds: list[dict]) -> dict:
    labelled = [(r, p) for r, p in zip(rows, preds) if r.get('office_id')]
    top1 = sum(p['office'] == r['office_id'] for r, p in labelled)
    p0_rows = [p for r, p in zip(rows, preds) if r.get('priority') == 'P0']
    has_safety = preds and preds[0]['p0'] is not None
    return {'routing_top1': (top1, len(labelled)), 'auto': (len(labelled), len(labelled)), 'auto_correct': (top1, len(labelled)),
            'p0_caught': (sum(bool(p['p0']) for p in p0_rows), len(p0_rows)) if has_safety else (0, len(p0_rows)),
            'p0_false_alarms': sum(1 for r, p in zip(rows, preds) if p['p0'] and r.get('priority') != 'P0') if has_safety else 0,
            'to_person': (0, len(rows)), 'safety_rules': bool(has_safety)}


def score_eval(rows: list[dict], m: dict) -> dict:
    """Turn eval.py's percentages back into counts (it reports the shares; the denominators come from the rows)."""
    labelled = sum(1 for r in rows if r.get('office_id'))
    n_p0 = sum(1 for r in rows if r.get('priority') == 'P0')
    auto_n = round((m['auto_routed_pct'] or 0) * labelled / 100)
    return {'routing_top1': (round((m['routing_top1_pct'] or 0) * labelled / 100), labelled), 'auto': (auto_n, labelled),
            'auto_correct': (round((m['auto_routed_accuracy_pct'] or 0) * auto_n / 100), auto_n),
            'p0_caught': (round((m['p0_recall_pct'] or 0) * n_p0 / 100), n_p0), 'p0_false_alarms': m['p0_false_alarms'],
            'to_person': (round((m['human_review_pct'] or 0) * len(rows) / 100), len(rows)), 'safety_rules': True}


def run_v042(path: str, split: str | None, base: Path) -> dict | None:
    if not (base / 'eval' / 'eval.py').exists():
        return None
    out = Path(tempfile.mkdtemp(prefix='arzi_v042_')) / 'res.json'
    cmd = [sys.executable, '-m', 'eval.eval', str(Path(path).resolve()), '--out', str(out)] + (['--split', split] if split else [])
    subprocess.run(cmd, cwd=base, check=True, capture_output=True, text=True)
    return json.loads(out.read_text(encoding='utf-8'))['metrics']


def latency(rows: list[dict]) -> dict:
    """Milliseconds per complaint on this machine, offline: reading it, and reading plus filing it."""
    svc = fresh_service()
    read, filed = [], []
    for r in rows:
        t = time.perf_counter()
        svc.engine.analyse(r['text'])
        read.append((time.perf_counter() - t) * 1000)
        t = time.perf_counter()
        d = svc.create_draft(r['text'], synthetic=True)
        if not d.get('ticket_no'):
            try:
                svc.confirm_draft(d['draft_id'], insist=True)
            except Exception:  # noqa: BLE001
                pass
        filed.append((time.perf_counter() - t) * 1000)

    def q(xs, p):
        xs = sorted(xs)
        return round(xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))], 1)
    return {'read_p50_ms': q(read, .5), 'read_p95_ms': q(read, .95), 'file_p50_ms': q(filed, .5),
            'file_p95_ms': q(filed, .95), 'n': len(rows), 'mean_read_ms': round(statistics.mean(read), 1)}


def fmt(pair) -> str:
    a, b = pair
    return f'{a} of {b} ({round(100 * a / b)}%)' if b else 'n/a'


def table(results: dict) -> str:
    lines = ['| System | Right office first | Sent without a person | Right when sent alone | Emergencies caught | False emergency alarms |',
             '|---|---|---|---|---|---|']
    names = {'keyword': 'Keyword lookup', 'knn': 'kNN alone', 'v042': 'Arzi v0.4.2 (before the hackathon)',
             'v05_legacy': 'Arzi v0.5, old gate (reader + kNN)', 'v05_nocritic': 'Arzi v0.5, checks without critic',
             'v05': 'Arzi v0.5, adaptive (checks, critic on disagreement)'}
    for key, s in results.items():
        caught = fmt(s['p0_caught']) if s['safety_rules'] else 'none (no safety rules)'
        lines.append(f"| {names[key]} | {fmt(s['routing_top1'])} | {fmt(s['auto'])} | {fmt(s['auto_correct'])} | {caught} | "
                     f"{s['p0_false_alarms']} |")
    return '\n'.join(lines)


def by_behaviour(rows: list[dict], base: Path) -> dict:
    """v0.4.2 and v0.5 on each group of rows that tests one behaviour (the 'tests' field of the challenge set)."""
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(r.get('tests') or 'other', []).append(r)
    out = {}
    for name, rs in groups.items():
        f = Path(tempfile.mkdtemp(prefix='arzi_grp_')) / 'g.jsonl'
        f.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in rs) + '\n', encoding='utf-8')
        res = {}
        for key, m in (('v042', run_v042(str(f), None, base)), ('v05', run_v05(str(f), None, Settings())['metrics'])):
            if not m:
                continue
            s = score_eval(rs, m)
            n_p0 = s['p0_caught'][1]
            res[key] = {'office': s['routing_top1'], 'lane': (round((m['lane_accuracy_pct'] or 0) * len(rs) / 100), len(rs)),
                        'danger': (s['p0_caught'][0] + (len(rs) - n_p0 - s['p0_false_alarms']), len(rs))}
        out[name] = res
    return out


def behaviour_table(groups: dict) -> str:
    lines = ['| What the rows test | Rows | Right office first: v0.4.2 / v0.5 | Emergency call right: v0.4.2 / v0.5 | '
             'Right next step: v0.4.2 / v0.5 |', '|---|---|---|---|---|']
    short = lambda pair: f'{pair[0]} of {pair[1]}' if pair[1] else 'n/a'  # noqa: E731
    for name, res in groups.items():
        a, b = res.get('v042'), res['v05']
        cell = lambda k: f"{short(a[k]) if a else 'n/a'} / {short(b[k])}"  # noqa: E731
        lines.append(f"| {name} | {b['lane'][1]} | {cell('office')} | {cell('danger')} | {cell('lane')} |")
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('path')
    ap.add_argument('--split', choices=['dev', 'test'])
    ap.add_argument('--v042', default=str(BASELINE), help='folder of the v0.4.2 backend')
    ap.add_argument('--out', default=None)
    a = ap.parse_args()
    rows = load(a.path, a.split)
    problems = check_rows(rows)
    if problems:
        print(f'{len(problems)} labelling problems in {a.path} (fix them first; the scores would be wrong):')
        print('\n'.join('  - ' + x for x in problems[:30]))
        sys.exit(1)
    if len(rows) >= 1000:
        sys.exit('compare.py turns the percentages eval.py prints back into counts; that is exact only below 1000 rows.')
    simple = simple_methods(rows)
    results = {'keyword': score_simple(rows, simple['keyword']), 'knn': score_simple(rows, simple['knn'])}
    m042 = run_v042(a.path, a.split, Path(a.v042))
    if m042:
        results['v042'] = score_eval(rows, m042)
    def variant(mode: str, critic: str) -> dict:
        st = Settings()
        st.routing_mode, st.critic = mode, critic
        return run_v05(a.path, a.split, st)['metrics']
    results['v05_legacy'] = score_eval(rows, variant('legacy', 'off'))
    if Settings().llm_enabled:      # without a key there is no AI reader, so no disagreement and no critic
        results['v05_nocritic'] = score_eval(rows, variant('adaptive', 'off'))
    m05 = variant('adaptive', 'auto')
    results['v05'] = score_eval(rows, m05)
    lat = latency(rows)
    print(f"\nComparison on {a.path} ({a.split or 'all rows'}, {len(rows)} complaints, "
          f"{sum(1 for r in rows if r.get('office_id'))} with an office label, "
          f"{sum(1 for r in rows if r.get('priority') == 'P0')} emergencies; offline: keyword rules + hash embedder)\n")
    print(table(results))
    print(f"\nSpeed of v0.5 on this machine (offline, {lat['n']} complaints): reading {lat['read_p50_ms']} ms median, "
          f"{lat['read_p95_ms']} ms at the 95th percentile; reading and filing {lat['file_p50_ms']} ms median, "
          f"{lat['file_p95_ms']} ms at the 95th percentile.")
    groups = None
    if any(r.get('tests') for r in rows):
        groups = by_behaviour(rows, Path(a.v042))
        print('\nBy behaviour ("emergency call right" = raised when it should be and not raised when it should not; '
              '"right next step" = sent, asked, split, sent to a person, redirected or raised as an emergency, as labelled):\n')
        print(behaviour_table(groups))
    if not m042:
        print('\n(v0.4.2 not found: pass --v042 with the folder of its backend to include it.)')
    print('AI alone: not run (no OpenAI key).' if not Settings().llm_enabled else 'AI alone: see eval.eval with the key set.')
    if a.out:
        Path(a.out).write_text(json.dumps({'path': a.path, 'split': a.split, 'results': results, 'latency': lat, 'by_behaviour': groups,
                                           'v05_metrics': m05, 'v042_metrics': m042}, ensure_ascii=False, indent=2),
                               encoding='utf-8')


if __name__ == '__main__':
    main()

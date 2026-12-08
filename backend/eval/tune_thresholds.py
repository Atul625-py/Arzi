"""Re-tune Arzi's cut-offs for a new embedder or AI model (v0.5). Run from backend/ with the key in .env:

    python -m eval.tune_thresholds                      # or: make tune
    python -m eval.tune_thresholds --rpm 10 --limit 100 # free tier: stay under 10 requests a minute, ~100 complaints

Embedding models are not retrained. Each model has its own scale of similarity, so the cut-offs that decide
"same problem, group it" (merge) and "maybe the same, show a person" (hint) are chosen again, and so is the routing
gate. Everything is chosen on the development split only; the test split is never used.

Only the first pass calls the API: one reading per complaint plus its embeddings. Answers are cached, so the other
15 passes are quick, and a stopped run (Ctrl+C) loses nothing already received. The first pass shows progress. It
prints a table and the lines to paste into backend/.env."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from arzi.config import Settings  # noqa: E402
from eval.eval import assign_split, run  # noqa: E402

DATA = 'data/eval/synthetic_300.jsonl'
MERGES = [0.45, 0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9]
GATES = [0.4, 0.45, 0.5, 0.55, 0.6, 0.65]


def f1(p: float | None, r: float | None) -> float:
    return 0.0 if not p or not r else 2 * p * r / (p + r)


def choose_merge(results: dict[float, dict], min_precision: float = 95.0) -> float:
    """The merge cut-off with the best duplicate F1 among those whose precision stays at or above min_precision
    (a wrong merge hides a complaint inside someone else's issue, so precision comes first)."""
    ok = {m: r for m, r in results.items() if (r['duplicate_precision_pct'] or 0) >= min_precision}
    pool = ok or results
    return max(pool, key=lambda m: (f1(pool[m]['duplicate_precision_pct'], pool[m]['duplicate_recall_pct']), m))


def choose_gate(results: dict[float, dict], min_accuracy: float = 98.0) -> float:
    """The lowest gate whose automatic routing stays at or above min_accuracy: more complaints go straight to the
    office, none of them to the wrong one more often than the bar allows."""
    ok = [g for g, r in results.items() if (r['auto_routed_accuracy_pct'] or 0) >= min_accuracy]
    return min(ok) if ok else max(results)


def dev_subset(limit: int) -> str:
    """The development split, or whole duplicate groups of it up to about `limit` complaints (groups are never cut,
    so the duplicate figures stay meaningful). Returns the path of the file to evaluate."""
    rows = [json.loads(l) for l in Path(DATA).read_text(encoding='utf-8').splitlines() if l.strip()]
    rows = [r for r in rows if 'text' in r and assign_split(r) == 'dev']
    if limit:
        groups: dict[str, list] = {}
        for r in rows:
            groups.setdefault(r.get('cluster_id') or r.get('id'), []).append(r)
        picked: list = []
        for g in sorted(groups.values(), key=len, reverse=True):     # bigger groups first: they carry the duplicates
            if len(picked) >= limit:
                break
            picked += g
        rows = picked
    out = Path(tempfile.mkdtemp(prefix='arzi_tune_')) / 'dev.jsonl'
    out.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in rows) + '\n', encoding='utf-8')
    return str(out)


def settings_for(rpm: float) -> Settings:
    s = Settings()
    if rpm:
        s.llm_min_interval_s = 60.0 / rpm
    return s


def preflight(rpm: float) -> str:
    """One complaint through the AI before the long run: shows the error at once (a wrong key, an exhausted daily
    quota) instead of after hundreds of slow retries. Returns the embedder's name."""
    from arzi.service import ArziService
    s = settings_for(rpm)
    s.db_url = f"sqlite:///{tempfile.mkdtemp(prefix='arzi_tune_')}/probe.db"
    t = time.monotonic()
    svc = ArziService(s)                      # embeds the 57 seed examples: the embedding call is checked here
    src = svc.create_draft('Aliganj sector C mein teen din se paani nahi aa raha', synthetic=True)['complaint']['extraction_source']
    st, took = svc.engine.llm.stats, time.monotonic() - t
    print(f'Embedder: {svc.engine.embedder.name}; AI: {s.ai_provider if s.llm_enabled else "off (keyword rules)"}; '
          f'model: {s.llm_model if s.llm_enabled else "-"}. Development split only.')
    if s.llm_enabled and src != 'llm':
        sys.exit(f'\nThe test call to {s.llm_model} failed, so tuning would measure the keyword rules, not the AI:\n  '
                 f'{st.get("last_error")}\nA 429 or RESOURCE_EXHAUSTED means the rate limit or the daily quota: wait, or run with '
                 f'--rpm 5 --limit 60. Check the limits for this model in Google AI Studio.')
    print(f'Test call fine ({took:.1f} s with start-up).\n')
    return svc.engine.embedder.name


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--rpm', type=float, default=0, help='at most this many AI requests a minute (free tier: 5 to 10)')
    ap.add_argument('--limit', type=int, default=0, help='tune on whole duplicate groups up to about this many complaints')
    a = ap.parse_args()
    emb = preflight(a.rpm)
    data = dev_subset(a.limit)
    n = sum(1 for _ in open(data, encoding='utf-8'))
    started = time.monotonic()

    def progress(k, total, st):
        if k % 10 and k != total:
            return
        per = (time.monotonic() - started) / k
        print(f'  first pass, the only one that calls the API: {k}/{total} complaints, AI calls {st["calls"]}, '
              f'from cache {st["cache_hits"]}, failed {st["errors"]}, about {per * (total - k) / 60:.0f} min left', flush=True)

    print(f'{n} development complaints; {len(MERGES) + len(GATES)} passes.'
          + (f' Pacing: at most {a.rpm:g} AI requests a minute.' if a.rpm else ''), flush=True)
    merges, first = {}, True
    for m in MERGES:
        s = settings_for(a.rpm)
        s.cluster_thresholds[emb] = (m, round(m - 0.1, 2))
        res = run(data, None, s, on_row=progress if first else None)['metrics']
        if first:
            failed = (res.get('llm_usage') or {}).get('errors', 0)
            if failed:
                print(f'\n{failed} AI calls failed (last: {(res.get("llm_usage") or {}).get("last_error")}). Those complaints '
                      'were read by the keyword rules, so these numbers mix the two. Answers received are cached: '
                      'wait a few minutes and run make tune again (add --rpm 5 on a free tier).\n')
            print('\n| merge | hint | duplicate precision | duplicate recall |\n|---|---|---|---|', flush=True)
            first = False
        merges[m] = res
        print(f"| {m} | {round(m - 0.1, 2)} | {res['duplicate_precision_pct']} | {res['duplicate_recall_pct']} |", flush=True)
    best_m = choose_merge(merges)

    gates = {}
    print('\n| gate | sent automatically | right when sent alone |\n|---|---|---|', flush=True)
    for g in GATES:
        s = settings_for(a.rpm)
        s.cluster_thresholds[emb] = (best_m, round(best_m - 0.1, 2))
        s.gate_threshold = g
        res = run(data, None, s)['metrics']
        gates[g] = res
        print(f"| {g} | {res['auto_routed_pct']} | {res['auto_routed_accuracy_pct']} |", flush=True)
    best_g = choose_gate(gates)

    tag = emb.upper()
    print('\nPaste into backend/.env (chosen on the development split; then score the test split once):\n')
    print(f'ARZI_MERGE_{tag}={best_m}\nARZI_HINT_{tag}={round(best_m - 0.1, 2)}\nARZI_GATE_THRESHOLD={best_g}')


if __name__ == '__main__':
    main()

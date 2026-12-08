#!/usr/bin/env bash
# Run the browser checks (console, citizen app, simulated partner portal), each against its own fresh database
# with the demo seeded.
# Needs once: pip install playwright && python -m playwright install chromium
# Usage: frontend/e2e/run_checks.sh          (or: make browser-check)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PORT="${ARZI_PORT:-8000}"
export ARZI_URL="http://localhost:$PORT"

for app in console citizen; do
  if [ ! -d "$ROOT/frontend/$app/dist" ]; then
    (cd "$ROOT/frontend/$app" && npm install && npm run build)
  fi
done

run_one() {
  local name=$1 dir pid status=0
  dir="$(mktemp -d)"
  ( cd "$ROOT/backend" && exec env ARZI_DB_URL="sqlite:///$dir/e2e.db" ARZI_SEED_DEMO=1 ARZI_RATE_LIMIT=0 \
      python -m uvicorn arzi.api:app --port "$PORT" ) >"$dir/server.log" 2>&1 &
  pid=$!
  for _ in $(seq 1 60); do
    curl -sf "$ARZI_URL/api/health" >/dev/null && break
    sleep 0.5
  done
  echo "== $name check (server log: $dir/server.log)"
  python "$ROOT/frontend/e2e/check_$name.py" || status=$?
  kill "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
  return $status
}

run_one console
run_one citizen
run_one partner
echo "All three checks passed. Screenshots are in frontend/e2e/shots/"

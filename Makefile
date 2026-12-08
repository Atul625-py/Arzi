.PHONY: install run test tune eval eval-test eval-challenge eval-compare eval-fresh seed reset console console-dev citizen citizen-dev apps api-spec browser-check lgd docker

install:
	@python -c "import sys; v = sys.version_info[:2]; sys.exit(0 if (3, 10) <= v <= (3, 14) else 'Arzi needs Python 3.10 to 3.14; this is ' + sys.version.split()[0])"
	cd backend && python -m pip install -r requirements.txt

run:
	cd backend && ARZI_SEED_DEMO=1 uvicorn arzi.api:app --reload --port 8000

test:
	cd backend && python -m pytest -q

# Development split of the 300 synthetic complaints (tune on this one)
eval:
	cd backend && python -m eval.eval data/eval/synthetic_300.jsonl --split dev

# Held-out split: score it once per round of changes, never tune on it
eval-test:
	cd backend && python -m eval.eval data/eval/synthetic_300.jsonl --split test

# Re-tune the grouping cut-offs and the routing gate for the configured AI and embedder (development split only)
# Free tier: make tune ARGS="--rpm 5 --limit 100" (at most 5 AI requests a minute, about 100 complaints)
tune:
	cd backend && python -m eval.tune_thresholds $(ARGS)

# v0.5 challenge set: 51 complaints written by the developer on 8 Dec 2026 (not independent)
eval-challenge:
	cd backend && python -m eval.eval data/eval/challenge_v05.jsonl

# Five systems on the same complaints (keyword lookup, kNN alone, v0.4.2, v0.5; AI alone needs a key).
# v0.4.2 must sit next to this folder:  git worktree add ../arzi-v042-baseline v0.4.2-pre-hackathon
eval-compare:
	cd backend && python -m eval.compare data/eval/synthetic_300.jsonl --split test --out eval/results_v05_compare_test.json
	cd backend && python -m eval.compare data/eval/challenge_v05.jsonl --out eval/results_v05_compare_challenge.json

# A set written by someone who has not seen the rules:  make eval-fresh FILE=path/to/set.jsonl
eval-fresh:
	cd backend && python -m eval.compare $(abspath $(FILE)) --out eval/results_fresh.json

seed:
	curl -s -X POST localhost:8000/api/admin/seed-demo

reset:
	curl -s -X POST localhost:8000/api/admin/reset

console:
	cd frontend/console && npm install && npm run build

console-dev:
	cd frontend/console && npm run dev

citizen:
	cd frontend/citizen && npm install && npm run build

citizen-dev:
	cd frontend/citizen && npm run dev

apps: console citizen

# Regenerate the frozen API contract after changing a route (and update docs/API.md)
api-spec:
	python backend/tools/export_openapi.py

browser-check:
	frontend/e2e/run_checks.sh

# Import LGD villages: make lgd FILE=path/to/villages.csv
lgd:
	cd backend && python -m arzi.lgd $(abspath $(FILE)) --district Lucknow

# One container with both web apps (written 8 Dec 2026, not yet built: see the note in the Dockerfile)
docker:
	docker compose up --build

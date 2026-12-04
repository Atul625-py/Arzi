.PHONY: install run test eval eval-test seed reset console console-dev citizen citizen-dev apps api-spec browser-check lgd

install:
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

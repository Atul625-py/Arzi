.PHONY: install run test eval seed reset console console-dev

install:
	cd backend && python -m pip install -r requirements.txt

run:
	cd backend && ARZI_SEED_DEMO=1 uvicorn arzi.api:app --reload --port 8000

test:
	cd backend && python -m pytest -q

eval:
	cd backend && python -m eval.eval data/eval/sample_demo_labelled.jsonl

seed:
	curl -s -X POST localhost:8000/api/admin/seed-demo

reset:
	curl -s -X POST localhost:8000/api/admin/reset

console:
	cd frontend/console && npm install && npm run build

console-dev:
	cd frontend/console && npm run dev

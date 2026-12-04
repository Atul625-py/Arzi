# Arzi v0.3

**Every voice, the right desk.** Arzi is the AI intake, triage and routing engine for Uttar Pradesh's public
grievances (AI Kaushal 2026, use case *Universal Intake, Triage & Routing Engine*). This repository holds the
working backend (the complete pipeline, database, HTTP API, tests and the evaluation script) and the officer
console. The citizen app is the next front end to build, against the API described below.

All demo complaints, people and numbers are **synthetic**. Lucknow place names are real so routing is realistic.

## Status

| Part | State |
|---|---|
| Masking of Aadhaar (Verhoeff check), phone, email, PAN, names in letters | Built, tested |
| Offline rules extractor (Hindi, Hinglish, English; splits multi-problem letters) | Built, tested |
| Triage: safety rules (P0), hazards (P1 floor), scope redirects, clarify questions, priority with reasons | Built, tested |
| Places: both scripts, sector beats locality, GPS nearest, urban or rural | Built, tested (seed gazetteer) |
| Routing table + confidence gate (model and kNN must agree, place must resolve) + top-3 for reviewers | Built, tested |
| Learning memory: reviewer decisions become examples immediately | Built, tested |
| Issue clustering (problem type + place + time + meaning), parent-locality naming, "kept apart" issues | Built, tested |
| Ticket numbers, read-back in Hindi, emergency auto-filing, redirects, simulated SMS, officer updates to all linked citizens | Built, tested |
| Encrypted contact vault (opened only with a logged reason), hash-chained audit log | Built, tested |
| OpenAI: structured extraction with evidence check, handwriting reading, speech-to-text, embeddings, response cache | Built; tested against a stub; **live test when credits arrive** |
| Evaluation script (category, routing top-1/top-3, auto-routing, review rate, urgent recall, P0 false alarms, duplicate precision/recall) | Built; runs on a 27-row sample |
| Officer console (React + Leaflet): priority queue, issue page, hotspot map, human review, audit log, demo tools | Built; every page and action checked in a headless browser against the live API |
| Citizen app (React PWA) | **Not built yet** (lane A) |
| 300-complaint labelled synthetic set, LGD import, verified office list | **Not built yet** (lane C, this week) |

## Quick start

Python 3.11 or newer (tested on 3.13).

```bash
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp ../.env.example .env                                 # works without a key; add OPENAI_API_KEY when credits arrive
ARZI_SEED_DEMO=1 uvicorn arzi.api:app --reload --port 8000
```

Open http://localhost:8000/docs for interactive API docs. With `ARZI_SEED_DEMO=1` the first start files 27
synthetic complaints so the queue, map and review screens have data.

Build the officer console once (Node 18 or newer; tested on Node 22), then restart the API:

```bash
cd frontend/console
npm install
npm run build          # writes frontend/console/dist, which the API serves
```

Open http://localhost:8000/ and it redirects to the console at `/console/`. While changing the console, run
`npm run dev` instead: it opens on http://localhost:5174/console/ and forwards `/api` to the backend on port 8000.

```bash
python -m pytest -q                                          # 39 tests, about 7 seconds
python -m eval.eval data/eval/sample_demo_labelled.jsonl     # metrics table
```

## Officer console

`frontend/console`: React 18, React Router (hash URLs, so the API can serve it as static files) and Leaflet. Fonts
are bundled, so it works without internet except for the map tiles.

| Page | What the officer does there |
|---|---|
| Priority queue | Sees issues, not single complaints, ranked by safety, people affected, vulnerable people and time open. Header numbers, an emergency banner, filters by category, search, and a side card of complaints waiting for review. |
| Issue | Complaints per 4 hours, every linked complaint (masked), why they were linked and which nearby issues were kept apart, the office and time left. Posts one update to every linked citizen, or marks the issue resolved. |
| Hotspot map | One circle per issue, sized by linked complaints and coloured by priority, for 24 hours, 7 days or 30 days, with category filters and the top issues. |
| Human review | For each held complaint: what the citizen sent, what was extracted, why it was not routed automatically (both signals and the place), and the top three offices. Route, choose another office, split into two complaints, ask the citizen a question, or open the sealed phone number with a reason. Every choice is learned at once. |
| Audit log | Every action, newest first, with a badge showing whether the hash chain verifies. Views of contact details are highlighted. |
| Demo tools | Until the citizen app exists: file a complaint as a citizen through the real pipeline (six scripted examples), answer the follow-up question, see the Hindi read-back and the simulated SMS. Load or clear the demo data. |

The officer's name is set from the round button at the top right and is recorded in the audit log; it can be
written in Hindi. If the API sets `ARZI_OFFICER_TOKEN`, enter the same token there.

## How a complaint flows

| Step | What happens | File |
|---|---|---|
| 1 Mask | Identifiers become tokens such as `[PHONE_1]`; originals go to the encrypted vault. Fails closed. | `arzi/pii.py` |
| 2 Extract | OpenAI structured output (strict JSON schema) when available; keyword rules otherwise. An evidence check removes any detail the complaint does not actually say. | `arzi/extract.py`, `arzi/llm.py`, `arzi/rules_extract.py`, `arzi/prompts.py` |
| 3 Place | The most specific place, in either script, or GPS; decides urban or rural. | `arzi/places.py` |
| 4 Triage | Fixed order: safety rules, AI-flagged emergency, scope, missing details. Rules set the priority floor; extracted signals raise it, never above P1. | `arzi/triage.py` |
| 5 Vote | The nearest labelled examples vote on the category. | `arzi/memory.py`, `arzi/embed.py` |
| 6 Gate | Office from the routing table. Automatic only if both signals agree, the place resolved and confidence passes the threshold; otherwise a person picks from the top three. | `arzi/routing.py` |
| 7 File | Ticket, one item per problem, join or create an issue, messages, audit. | `arzi/service.py`, `arzi/cluster.py`, `arzi/store.py` |

## API for the front ends

Citizen (lane A):

| Method and path | Use |
|---|---|
| `POST /api/drafts` (multipart: `text`, `audio`, `image`, `lat`, `lon`) | Start a complaint. Returns the read-back, and `emergency`, `followup` or `redirect` when relevant. |
| `POST /api/drafts/text` (JSON `{text}`) | Same, for typed text (also handy for curl and a Telegram bot). |
| `POST /api/drafts/{draft_id}/answer` (`{field, answer}`) | Answer the one follow-up question, usually the place. |
| `POST /api/drafts/{draft_id}/confirm` (`{insist}`) | File it. Returns the ticket, the office, `others_reported` and the SMS text. `insist: true` files a redirect anyway. |
| `GET /api/track/{ticket_no}` | Timeline and messages for the tracking screen. |

A draft response looks like this (trimmed):

```json
{
  "draft_id": "4f0c...", "ticket_no": null, "lane": "route", "priority": "P1",
  "text_masked": "Gomti Nagar mein chaar din se paani nahi aa raha ... Mera number [PHONE_1] hai.",
  "readback": {
    "speak_hi": "हमने समझा: गोमती नगर में पानी नहीं आ रहा, 4 दिन से। शिकायत जलकल विभाग, नगर निगम लखनऊ को भेजी जाएगी। क्या यह सही है?",
    "items": [{"problem_hi": "पानी नहीं आ रहा", "place_hi": "गोमती नगर", "duration_days": 4,
               "vulnerable_hi": ["बुज़ुर्ग"], "office_hi": "जलकल विभाग, नगर निगम लखनऊ", "priority": "P1"}]
  },
  "emergency": null, "followup": null, "redirect": null,
  "complaint": {"issues": [{"extraction": {}, "place": {}, "triage": {}, "route": {}}]}
}
```

Officer console (lane D). Send `X-Arzi-Officer: <name>`, or `<token>:<name>` when `ARZI_OFFICER_TOKEN` is set;
URL-encode the name so it can be written in Hindi.

| Method and path | Use |
|---|---|
| `GET /api/queue` | Issues ranked (safety, people affected, vulnerable people, time open), each with `why`, SLA and route confidence; plus header stats. |
| `GET /api/issues/{id}` | Linked complaints, complaints per 4 hours, and `why_linked` including issues kept apart. |
| `POST /api/issues/{id}/update` (`{text, status}`) | One update to every linked citizen; `status: resolved` closes it. |
| `GET /api/review` | Items waiting for a person: signals, reason, top three offices, similar past decisions. |
| `POST /api/review/{item_id}/decision` | `route`, `reroute`, `split` (`splits: [{category, office_id}]`) or `ask`. Each decision is learned at once. |
| `POST /api/items/{item_id}/contact` (`{reason}`) | Opens sealed phone numbers; the reason is logged. |
| `GET /api/map?days=7` | Issues with coordinates and points for the hotspot map. |
| `GET /api/audit` | Recent audit entries and whether the hash chain verifies. |
| `GET /api/offices`, `GET /api/categories` | Lists for dropdowns. Offices carry a short label (`short_en`); each category lists the offices the routing table allows for it. |

## Rules are data

Officers can review and change these without touching code:

- `data/categories.yaml`: 10 categories, keywords and subcategories in three languages
- `data/emergency.yaml`: life-safety phrases with helplines, plus hazards that set a P1 floor
- `data/scope.yaml`: requests IGRS does not take as grievances, and where to send them
- `data/offices.yaml`: offices with `verified: true` only where a public source confirms it
- `data/routing.yaml`: category x subcategory x urban or rural to office, with the reason shown to reviewers
- `data/gazetteer_lucknow.csv`: localities, Gomti Nagar sectors, the 8 blocks, and 3 demo villages
- `data/seed_examples.jsonl`: 57 labelled synthetic examples for the kNN vote

## When the OpenAI credits arrive

1. Put the key and the model names you were given in `backend/.env`. Every model name is configurable.
2. Check `GET /api/health`: `llm` should be `true` and the embedder `openai`.
3. Run the stub-free checks: about 20 typed complaints, 10 Hinglish voice notes and 5 handwritten letters.
4. Re-run the evaluation. Every response is cached under `data/cache`, so re-runs cost nothing. `llm_stats` in
   `/api/health` and in the eval output show tokens used.
5. Cosine scales differ between embedders, so re-tune `ARZI_MERGE_OPENAI`, `ARZI_HINT_OPENAI` and
   `ARZI_GATE_THRESHOLD` on the dev split.

## Decisions and honest limits

- **Storage:** SQLite now. Set `ARZI_DB_URL` to a PostgreSQL URL to switch. At hackathon scale, vector search runs
  in numpy, so pgvector is optional.
- **Offline fallback embedder:** it uses the same keyword lists as the rules extractor, so offline the two routing
  signals are not fully independent. It reaches about 88% leave-one-out category accuracy on the 57 seed examples
  (without the keyword concepts it was 25%). On laptops, `ARZI_EMBED_PROVIDER=e5` (see `requirements-optional.txt`)
  gives an independent offline signal; it has not been measured yet because the model could not be downloaded in
  the build environment.
- **Thresholds are starting points,** to be tuned on the dev split of the 300-complaint set, never on test.
- **Only 3 of 17 offices are verified** (Jal Kal Vibhag, Jal Jeevan Mission Lucknow, MVVNL). The rest are reasonable
  defaults for the district grievance cell to confirm.
- **Coordinates are approximate,** villages in the gazetteer are marked demo, and LGD codes are empty until the LGD
  download is imported.
- **Simulated in the MVP:** SMS and WhatsApp delivery (messages are stored and shown), the duty-officer page, and the
  IGRS hand-off. Officer access is a shared token; there is no rate limiting yet.
- **Console sign-in:** there are no officer accounts. The name typed in the console is trusted, and the optional shared
  token is the only check. Map tiles come from OpenStreetMap and need internet; without it the issues still appear on a
  blank background with a note.
- **The sample evaluation is not a result:** the rules were written while looking at those 27 complaints.

## Team lanes

| Lane | Owner of | Starts with |
|---|---|---|
| A Intake and speech | Citizen PWA (`frontend/citizen`, to create) | `POST /api/drafts` with audio, then read-back, confirm, track |
| B AI core and integration | `backend/arzi/*`, prompts, thresholds, merges | Live OpenAI checks when credits arrive |
| C Data and evaluation | `backend/data/*`, `backend/eval/*` | Verify offices, import LGD, build the 300-complaint set |
| D Officer console | `frontend/console` (built) | Rehearse the demo path; then filters by office and an office-level login |

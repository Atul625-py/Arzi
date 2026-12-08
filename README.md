# Arzi v0.5 (built at the AI Kaushal hackathon, 8 to 9 December 2026)

**What is new since v0.4.2 is listed in [HACKATHON.md](HACKATHON.md)**: only those features are part of the
hackathon submission and demo. The rest of this file describes the whole system.

**Every voice, the right desk.** Arzi is the AI intake, triage and routing engine for Uttar Pradesh's public
grievances (AI Kaushal 2026, use case *Universal Intake, Triage & Routing Engine*). This repository holds the
backend (the whole pipeline, database, HTTP API, tests, evaluation), the citizen app and the officer console.

All demo complaints, people and numbers are **synthetic**. Lucknow place names are real so routing is realistic.

## Status

| Part | State |
|---|---|
| Masking of Aadhaar (Verhoeff check), phone, email, PAN, names in letters | Built, tested |
| Offline rules extractor (Hindi, Hinglish, English; splits multi-problem complaints, keeps the citizen's order) | Built, tested, evaluated |
| Triage: safety rules (P0), hazards (P1 floor), scope redirects, follow-up questions, priority with reasons | Built, tested, evaluated |
| Places: both scripts, sector beats locality, GPS nearest, urban or rural | Built, tested (hand-made gazetteer of 35 places) |
| Routing table and confidence gate (model and kNN must agree, place must resolve) with the top three for reviewers | Built, tested; gate tuned to 0.5 on the dev split |
| Learning memory: reviewer decisions become labelled examples at once | Built, tested |
| Issue clustering (problem type, place, time, meaning), "kept apart" issues | Built, tested, evaluated |
| Tickets, Hindi read-back, emergency auto-filing, redirects, simulated SMS, officer updates to every linked citizen | Built, tested |
| Citizen tracking with a 6-character code, "was it fixed?" feedback that reopens the issue | Built, tested |
| Encrypted contact vault (opened only with a logged reason), hash-chained audit log | Built, tested |
| Rate limits on the citizen endpoints | Built, tested |
| AI providers: OpenAI or Gemini (structured extraction with evidence check, handwriting reading, speech-to-text, embeddings, cache); Gnani Prisma for voice | Built; tested against stand-ins; **live test needs keys** (v0.5 added Gemini and Gnani) |
| Citizen app (React PWA, Hindi first, English toggle): voice, typing, photo, read-back, tracking | Built; every path checked in a headless browser at phone size |
| Officer console (React + Leaflet): queue, issue page, hotspot map, human review, audit log, demo tools | Built; every page checked in a headless browser |
| 300 labelled synthetic complaints, evaluation with a held-out test split | Built; results below |
| Office list | 16 of 19 offices verified from public sources, each with its source |
| Emergencies in context | v0.5: a danger phrase is an emergency only when it is happening now; past, denied or possible danger is read as such, and Arzi asks "is anyone in danger right now?" when unsure. Only an officer clears an emergency, with a logged reason |
| Questions that change the decision | v0.5: at most two, and only when an answer would change the office, the priority or the lane; the citizen sees why it is asked |
| Evidence for officers | v0.5: the words behind each fact highlighted in the masked complaint; facts nobody said marked "Not said"; the rule and its source |
| Personal cases | v0.5: two people's pensions, certificates or ration cards are never merged into one issue |
| Privacy | v0.5: only phone numbers are sealed, and deleted 30 days after the problem is resolved; voice transcripts and photo text are not cached |
| Desk views | v0.5: an officer picks a desk (one office) or the district grievance cell; the queue, map and connected problems show that office only, a desk changes only its own issues, and every desk reads one database, so a change at one desk shows at the others within 5 seconds. A view, not a login |
| Connected problems | v0.5: suggests when open problems in different departments are commonly connected (a power cut and no water in one area); an officer confirms or rejects; nothing is merged |
| Integration API | v0.5: `POST /api/v1/analyze` for existing systems (API key, rate limit, repeat-safe, batch, hand-off); a simulated example portal at `/partner/` |
| Responsibility rules | v0.5: every routing rule has an id, a reason and what it rests on (`data/routing.yaml`); the kind of road decides Nagar Nigam, PWD, Gram Panchayat or NHAI |
| Comparison with simple methods and v0.4.2 | v0.5: a 51-complaint challenge set written by the developer (not independent) and `eval/compare.py`; results below |
| Docker | v0.5: `Dockerfile` and `docker-compose.yml` written and the compose file validated; **the image has not been built yet** (no Docker daemon in the build workspace) |
| LGD village import | Importer built and tested on a made-up file; **not yet run on a real LGD download** |
| API contract | v0.5 in `docs/API.md` and `docs/openapi.json` (28 paths), guarded by a test |

## Quick start

Python 3.10 to 3.14 (all five tested; 3.15 is not supported yet) and Node 18 or newer (tested on Node 22).
Check with `python --version`: on Python 3.9 or older, `pip install` stops with "No matching distribution found".
A virtual environment keeps the Python it was made with, so after installing a newer Python, delete `backend/.venv`
and make it again.

```bash
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp ../.env.example .env                                 # works without a key; for Gemini see "Switching the AI on"
cd ..
make apps                                               # builds frontend/console/dist and frontend/citizen/dist
                                                        # no make (Windows)? run npm install && npm run build in each
cd backend && ARZI_SEED_DEMO=1 uvicorn arzi.api:app --reload --port 8000
```

| Open | What |
|---|---|
| http://localhost:8000/app/ | Citizen app (try it at phone size in the browser's device mode) |
| http://localhost:8000/console/ | Officer console (http://localhost:8000/ redirects here) |
| http://localhost:8000/partner/ | A **simulated** department portal that uses the integration API (not a government site) |
| http://localhost:8000/docs | Interactive API docs |

With `ARZI_SEED_DEMO=1` the first start files 34 synthetic complaints so the queue, map and review screens have
data. While changing a front end, `make citizen-dev` (http://localhost:5175/app/) or `make console-dev`
(http://localhost:5174/console/) reload on save and forward `/api` to port 8000.

**On a phone:** the microphone and GPS only work on a secure page. `localhost` counts, a laptop's address on the
Wi-Fi (`http://192.168.x.x:8000`) does not. For the demo, either use the laptop browser in device mode, or put the
server behind HTTPS (for example a tunnel) and set `ARZI_PUBLIC_URL` to that address so tracking links in the
SMS text point to it. Typing, the place list and tracking work over plain HTTP.

**With Docker** (written at the hackathon, not yet built, so check it first): `docker compose up --build`, then the
same addresses. Settings come from `backend/.env` at run time; no key or database goes into the image.

```bash
make test           # 171 tests, about 30 seconds
make eval           # development split of the 300 synthetic complaints
make eval-compare   # v0.5 against a keyword lookup, kNN alone and v0.4.2 (see backend/eval/RESULTS.md)
make browser-check  # both apps driven in Chromium (needs: pip install playwright; python -m playwright install chromium)
```

## Citizen app

`frontend/citizen`: React 18, hash URLs (so the API can serve it as static files), bundled Devanagari fonts, a
web manifest and a service worker that caches only the app itself, never API answers.

| Screen | What the citizen does there |
|---|---|
| Home | One big "बोलकर बताएँ" (speak) button, plus type, photo of a written letter, track a complaint, and "your complaints" with live statuses (kept on this phone only) |
| Privacy | Shown once before the first complaint: what is collected, why, that voice and photos go to OpenAI to become text, that officers never see the number or name, and that this is a demo |
| Voice | Records with a live loudness meter and timer; the server turns speech into text |
| Type | Live chips while typing (problem, place, how long, who is affected) from the keyword rules, with the emergency numbers the moment a safety phrase appears |
| Photo | Takes or chooses a photo of a written complaint, shrunk on the phone before upload |
| Check | The read-back in Hindi (and spoken aloud with the phone's own voice, where it has one), one card per problem, the office it will go to, an optional mobile number, and the one follow-up question or the "this belongs elsewhere" suggestion when needed |
| Done | Ticket number, tracking code, how many neighbours reported the same problem, and the SMS text that would be sent |
| Track | Timeline, officer updates, and once resolved: "was it fixed?" A "no" with a comment reopens the issue for everyone linked to it |

An emergency is filed as soon as it is recognised; the citizen sees 112 and the service helpline first and can add
a phone number afterwards. Every emergency becomes an issue the officer can open from the queue: one that no
department covers (a fire, a medical emergency, a missing child) goes to the duty officer's desk under its own name,
never as "problem not clear". Without an OpenAI key, voice and photo fail honestly ("this service is not available
right now, please type") rather than pretending.

## Officer console

`frontend/console`: React 18, React Router and Leaflet. Fonts are bundled, so it works offline except for map tiles.

| Page | What the officer does there |
|---|---|
| Priority queue | Issues, not single complaints, ranked by safety, people affected, vulnerable people and time open. Header numbers, an emergency banner, filters, search, a "reopened by a citizen" chip, and a side card of complaints waiting for review. |
| Issue | Complaints per 4 hours, every linked complaint (masked), why they were linked and which nearby issues were kept apart, the office with where it was verified, time left, citizen feedback after resolving. Posts one update to every linked citizen, or marks the issue resolved. |
| Hotspot map | One circle per issue, sized by linked complaints and coloured by priority, for 24 hours, 7 days or 30 days. |
| Human review | What the citizen sent, what was extracted, why it was held (both signals and the place), and the top three offices. Route, choose another office, split into two, ask the citizen, or open the sealed phone number with a reason. Every choice is learned at once. |
| Audit log | Every action, newest first, with a badge showing whether the hash chain verifies. |
| Demo tools | Scripted complaints through the real pipeline, for rehearsing without a phone. Load or clear the demo data. |

The officer's name is set from the round button at the top right and recorded in the audit log; it can be written
in Hindi. If the API sets `ARZI_OFFICER_TOKEN`, enter the same token there. There are no officer accounts yet.

## How a complaint flows

| Step | What happens | File |
|---|---|---|
| 1 Mask | Identifiers become tokens such as `[PHONE_1]`; originals go to the encrypted vault. Fails closed. | `arzi/pii.py` |
| 2 Extract | OpenAI structured output (strict JSON schema) when available; keyword rules otherwise. An evidence check removes any detail the complaint does not actually say. | `arzi/extract.py`, `arzi/llm.py`, `arzi/rules_extract.py`, `arzi/prompts.py` |
| 3 Place | The most specific place, in either script, or GPS; decides urban or rural. | `arzi/places.py` |
| 4 Triage | Fixed order: safety rules, AI-flagged emergency, scope, missing details. Rules set the priority floor; extracted signals raise it, never above P1. | `arzi/triage.py` |
| 5 Vote | The nearest labelled examples vote on the category (k = 7, weighted by similarity). | `arzi/memory.py`, `arzi/embed.py` |
| 6 Gate | Office from the routing table. Automatic only if both signals agree, the place resolved and confidence (the lower of the two signals times the place score) is at least 0.5; otherwise a person picks from the top three. | `arzi/routing.py` |
| 7 File | Ticket, one item per problem, join or create an issue, messages, audit. | `arzi/service.py`, `arzi/cluster.py`, `arzi/store.py` |

## API

The full contract, with real request and response examples, is in [`docs/API.md`](docs/API.md);
[`docs/openapi.json`](docs/openapi.json) is the machine-readable copy. Within v0.4, fields may be added but nothing
is removed or renamed; `backend/tests/test_api_contract.py` fails if a route changes without `make api-spec`.

| Group | Routes |
|---|---|
| Citizen | `POST /api/drafts` (text, voice note or photo), `POST /api/drafts/text`, `POST /api/drafts/{id}/answer`, `POST /api/drafts/{id}/confirm`, `GET /api/track/{ticket}?k=CODE`, `POST /api/track/{ticket}/feedback`, `POST /api/preview`, `GET /api/places` |
| Officer (`X-Arzi-Officer` header) | `GET /api/queue`, `GET /api/issues/{id}`, `POST /api/issues/{id}/update`, `GET /api/review`, `POST /api/review/{item_id}/decision`, `POST /api/items/{item_id}/contact`, `GET /api/map`, `GET /api/audit` |
| Reference and admin | `GET /api/offices`, `GET /api/categories`, `GET /api/health`, `POST /api/admin/reset`, `POST /api/admin/seed-demo` |

**Tracking code.** Ticket numbers are sequential, so tracking needs a 6-character code derived from the ticket
with a secret (HMAC). It is never stored; the SMS text and the "done" screen carry it.

**Rate limits** per device per minute: 10 new complaints, 30 answers and confirmations, 90 previews, 60 tracking
views, 10 feedbacks. They live in memory and reset on restart; `ARZI_RATE_LIMIT=0` switches them off.

## Evaluation

**v0.5 against simpler methods and against v0.4.2**, on the same complaints, offline (`make eval-compare`):

| | Keyword lookup | kNN alone | v0.4.2 | v0.5 |
|---|---|---|---|---|
| Challenge set: right office first (of 37) | 23 | 24 | 31 | 36 |
| Challenge set: emergencies caught (of 12) | 12 | none | 10 | 12 |
| Challenge set: false emergency alarms | 9 | 0 | 7 | 0 |
| Test split: right office first (of 82) | 66 | 65 | 78 | 78 |
| Test split: emergencies caught (of 5) | 5 | none | 3 | 5 (regression check) |

The challenge set (`backend/data/eval/challenge_v05.jsonl`, 51 complaints) was written by the developer for the
behaviours v0.5 targets, so it shows what changed, not field accuracy; two bugs it found were fixed before these
numbers. The two test emergencies v0.4.2 missed became rules at the hackathon, so the test split is now a check that
nothing broke. Full tables, a breakdown by behaviour, speed and caveats: [`backend/eval/RESULTS.md`](backend/eval/RESULTS.md).

**The 300-complaint set.** 300 synthetic complaints written for this project (`backend/data/eval/synthetic_300.jsonl`: 113 Hinglish, 98 Hindi,
89 English), labelled from the written policy and split by duplicate group: 211 for development, 89 held out.
The engine ran **offline** (keyword rules and the hash embedder); the OpenAI path is not evaluated yet. Mistakes on
the development part were studied and fixed; the test part was scored once, after all changes.

| Metric | Development (211), v0.4.2 / v0.5 | Test (89), v0.4.2 / v0.5 |
|---|---|---|
| Category accuracy | 98.1% / 98.1% | 89.9% / 89.9% |
| First suggested office right | 98.9% / 99.5% | 95.1% / 95.1% |
| Right office in the top three | 100% / 100% | 97.6% / 97.6% |
| Sent to an office automatically | 91.4% / 91.4% | 90.2% / 90.2% |
| Accuracy of automatic routing | 98.8% / 99.4% | 98.6% / 98.6% |
| Urgent (P0/P1) recall | 100% / 100% | 89.7% / 93.1% |
| Emergency (P0) recall | 100% / 100% | 60% (3 of 5) / 100%, see above |
| Emergency false alarms | 0 / 0 | 0 / 0 |
| Duplicate precision / recall | 96.4% / 92.0%, both | 93.5% / 80.6%, both |

The v0.5 development gain is one complaint that was a known development error (tuning, not a measured gain).
What the v0.4.2 numbers said: automatic routing is right about 99% of the time when it happens; the keyword rules generalise
less well than the development numbers suggest (90% against 98%); and **emergencies are the weak spot offline**:
the two missed test emergencies ("strong smell of gas", "a child fell into an open borewell") used phrasings the
lists did not have. That is why the AI may raise an emergency the rules miss, and checking it is the first job when
credits arrive. These are team-written complaints, so real accuracy will be lower. The development column was re-measured on
6 December, after we found the embedding cache serving vectors made with old keyword lists; the test column was
not affected. Details, fixes and known label noise: [`backend/eval/RESULTS.md`](backend/eval/RESULTS.md).

## Rules are data

Officers can review and change these without touching code:

- `data/categories.yaml`: 10 categories, keywords and subcategories in three languages
- `data/emergency.yaml`: life-safety phrases with helplines, plus hazards that set a P1 floor
- `data/scope.yaml`: requests IGRS does not take as grievances, and where to send them
- `data/offices.yaml`: 19 offices; `verified: true` (16 of them) only with a public source, recorded next to it,
  and a `note` saying what the source does not settle
- `data/routing.yaml`: 29 responsibility rules (problem type, subcategory, urban or rural, and facts such as the kind
  of road), each with an id, the reason officers see, what it rests on and whether that is a public source
- `data/questions.yaml`: the questions Arzi may ask and their answers ("is anyone in danger right now?", the kind of
  road, how many people, since when, vulnerable people)
- `data/incident_links.yaml`: seven links between problems in different departments and the pension-backlog rule,
  written by the team and labelled as not official rules
- `data/gazetteer_lucknow.csv`: 35 places: localities, Gomti Nagar sectors, the 8 blocks, and 3 invented demo villages
- `data/seed_examples.jsonl`: 57 labelled synthetic examples for the kNN vote

## Importing villages from LGD

The Local Government Directory (lgdirectory.gov.in) lists every village with its code, block and tehsil. The
importer reads the villages CSV in the columns the India Data Portal publishes ("Villages LGD Codes":
`village_name`, `village_code`, `block_name`, `sub_district_name`, `district_name`, ...), and also accepts the
usual header variants of a spreadsheet downloaded from lgdirectory.gov.in and saved as CSV.

```bash
make lgd FILE=~/Downloads/villages.csv      # or: cd backend && python -m arzi.lgd villages.csv --district Lucknow
```

It writes `backend/data/gazetteer_lgd.csv`, which the server loads next to the hand-made gazetteer. A name already
in the hand-made gazetteer, a name shared by two villages of the district, and names under 5 letters are skipped
and listed. **LGD has no coordinates**, so imported villages are found by name, not by GPS, and their duplicates
are joined by place name. If the file has no Hindi column, Hindi complaints will not find those villages yet; the
next step is joining Hindi names by LGD code (UP's Bhulekh village list has both).

## Office verification

Each office in `data/offices.yaml` carries `source` (where it was checked, 5 December 2026) and `note` (what is
still open). The console shows both on the issue page.

- Verified (16): Jal Kal, Jal Jeevan Mission, MVVNL, the three Nagar Nigam desks and PWD (Lucknow's City Development
  Plan summary on lmc.up.nic.in), Gram Panchayat (UP Panchayat Raj Act 1947, section 15), District Supply Office,
  Social Welfare, Women Welfare (District Probation Officer), Divyangjan office, Tehsil (UP Revenue Code 2006,
  section 24), CMO, Basic Shiksha Adhikari, and (added 8 December) NHAI's Project Implementation Unit, Lucknow.
- Not verified (3): the duty officer's desk (added in v0.4.2 for emergencies no department covers; the alert to it
  is simulated), the District Malaria Officer (the office exists, but in the city fogging may be the Nagar
  Nigam's) and the district grievance cell (IGRS and 1076 are confirmed, Lucknow's cell page was not found).
- Helplines are shown to officers only where a government site or a news report gives them: 1533 (city civic
  helpline), 1912 (electricity), 18001212164 (rural water), 14568 (Kalyan Saathi, pensions), 1076 (CM Helpline),
  1033 (national highways).

## Switching the AI on: Gemini or OpenAI, and Gnani for voice

Without a key Arzi runs on its keyword rules. With one, an AI model reads complaints (and photos of letters), and
voice notes become text. **Gemini** works through its OpenAI-compatible endpoint, so the code path is the one already
tested for OpenAI. Gemini has no separate transcription model: the same model listens to the voice note. **Gnani
Prisma v3.0**, built for Indian languages and code-mixed speech, is tried first for voice when its key is set.

```bash
# backend/.env
ARZI_AI_PROVIDER=gemini            # or openai (the default)
GEMINI_API_KEY=...                 # from Google AI Studio; models default to gemini-3.5-flash-lite and gemini-embedding-001
GNANI_API_KEY=...                  # optional: Gnani Prisma first for voice, Gemini if it fails
```

1. Check `GET /api/health`: `ai.provider` should be `gemini`, `ai.speech` lists who transcribes voice, and
   `privacy.outside_ai_services` is what the citizen app's privacy notice names.
2. Re-tune the cut-offs for the new embedder and model: `make tune` (development split only). It first sends one
   test complaint, so a wrong key or an exhausted quota shows at once. Only its first pass calls the API (one reading
   per complaint), and it prints progress every 10 complaints; answers are cached, so Ctrl+C loses nothing. On the
   free tier, pace it: `make tune ARGS="--rpm 5 --limit 100"`. Paste the lines it prints into `backend/.env`.
3. Run the live checks: about 20 typed complaints, 10 Hinglish voice notes, 5 handwritten letters, and the challenge
   set (`make eval-challenge`), so the AI's own "danger now" reading is measured. `llm_stats` in `/api/health` shows
   calls and tokens.
4. Score the test split once at the end (`make eval-test`).

**Free tier: demo data only.** On Gemini's unpaid tier Google may use what is sent to improve its products, and
human reviewers may read it. Arzi masks names and numbers in typed text before any AI call, but voice notes and
photos go out as recorded. Use made-up complaints on the free tier; real complaints need the paid tier (or another
provider under a proper agreement). Gnani's data terms should be checked the same way before real use.

**Voice format:** the citizen app converts each recording to 16 kHz mono WAV in the browser (Gnani does not read
WebM), and the server cuts it into pieces of at most 29 seconds for Gnani, whose REST API takes 30 seconds per
request. Other formats are converted with ffmpeg if it is installed.

## Decisions and honest limits

- **Storage:** SQLite now. Set `ARZI_DB_URL` to a PostgreSQL URL to switch. Vector search runs in numpy at this scale.
- **Offline embedder:** it shares keyword lists with the rules extractor, so offline the two routing signals are not
  fully independent. `ARZI_EMBED_PROVIDER=e5` (see `requirements-optional.txt`) gives an independent offline signal;
  it has not been measured because the model could not be downloaded in the build environment.
- **The evaluation sets are synthetic and written by the people who built Arzi,** labelled from the same policy the
  routing table encodes. They measure whether Arzi follows the policy, not whether the policy matches every office's
  practice. The v0.5 challenge set was written by the developer and found two bugs that were then fixed, so it is no
  longer unseen. A set written by someone who has not seen the rules is the next step (`make eval-fresh FILE=...`).
- **Coordinates are approximate,** villages in the hand-made gazetteer are marked demo, and LGD codes are empty
  until a real LGD file is imported.
- **Simulated in the MVP:** SMS and WhatsApp delivery (messages are stored and shown), the duty-officer page, the
  IGRS hand-off and the partner portal at `/partner/`. The integration API is real, but no government system calls
  it. Officer access is a shared token; there are no accounts. **Desks are a view, not access control:** anyone with
  the console can pick any desk, so the server's desk rules stop mistakes, not a determined user. Accounts with an
  office attached are the next step before any real deployment.
- **Docker:** the files are written and the compose file validates, but the image has not been built; build it once on
  a laptop before the demo depends on it.
- **Rate limits are per address and in memory:** fine for one server, not for several behind a load balancer.
- **Map tiles** come from OpenStreetMap and need internet; without it issues still appear on a blank background.
- **Dependencies:** Python 3.12 and newer get the exact versions Arzi was built and evaluated with; 3.10 and 3.11 get
  the newest versions that still support them (marked lines in `requirements.txt`), and all tests pass on each.
  `opentelemetry-api` is pinned to 1.45.0 because 1.46.0 breaks FastAPI 0.165.0's built-in telemetry (API requests
  fail with a TypeError). Both were found by clean installs on 5 and 6 December.

## Team lanes

| Lane | Owner of | Next |
|---|---|---|
| A Intake and speech | `frontend/citizen` | Live voice tests with the key; HTTPS for the phone demo |
| B AI core and integration | `backend/arzi/*`, prompts, thresholds | Live OpenAI checks; re-tune the gate and merge thresholds on dev; build the Docker image once |
| C Data and evaluation | `backend/data/*`, `backend/eval/*` | Import a real LGD file; a fresh set written by someone who has not seen the rules (`make eval-fresh`) |
| D Officer console | `frontend/console` | Rehearse the demo path; filters by office |

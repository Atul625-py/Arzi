# Arzi API, v0.4

Frozen on 5 December 2026 for the offline build. The machine-readable contract is
[`openapi.json`](openapi.json), generated from the code. `backend/tests/test_api_contract.py` fails if a route is
added, removed or renamed without regenerating it (`make api-spec`), so the frontends and this document cannot
drift apart silently.

**Rule for v0.4:** fields may be added to responses, but no route, request field or response field is removed or
renamed. Anything that breaks that rule is v0.5.

## Basics

| | |
| --- | --- |
| Base URL | `http://localhost:8000`. The same server hosts the officer console at `/console/`, the citizen app at `/app/` and interactive docs at `/docs`. |
| Format | JSON in and out, UTF-8. Hindi is plain Devanagari. Times are UTC, written without a zone (`2026-12-04T18:43:20`). |
| Errors | `{"detail": "message"}` with 400 bad input, 401 officer token missing, 403 wrong tracking code or admin disabled, 404 not found, 409 not allowed in the current state, 429 too many requests, 503 AI service unavailable (the message tells the citizen to type instead). |
| Privacy | Every text field the API returns is already masked (`text_masked`). A phone number given at filing is sealed in the vault; officers see it only through `POST /api/items/{id}/contact`, with a reason that is logged. |
| Officer identity | Header `X-Arzi-Officer: <name>` (URL-encoded, so Hindi names work). If `ARZI_OFFICER_TOKEN` is set, the header must be `<token>:<name>`. This is a shared token for the demo, **not** a login system. |

### Rate limits

Counted per client address per minute, in memory (they reset when the server restarts). A 429 says
"Too many requests from this device. Please wait a minute and try again." Switch off with `ARZI_RATE_LIMIT=0`
(the browser checks do this).

| Endpoint | Limit per minute |
| --- | --- |
| `POST /api/drafts`, `POST /api/drafts/text` | 10 |
| `POST /api/drafts/{id}/answer`, `POST /api/drafts/{id}/confirm` | 30 |
| `POST /api/preview` | 90 |
| `GET /api/track/{ticket}` | 60 |
| `POST /api/track/{ticket}/feedback` | 10 |

### Words used in responses

| Field | Values |
| --- | --- |
| `lane` | `route` (sent to an office), `review` (an officer picks the office), `clarify` (one question for the citizen), `redirect` (not a district grievance; the right channel is named), `emergency` (filed at once, helplines shown) |
| `priority` | `P0` emergency, `P1` urgent, `P2` normal, `P3` low |
| item `status` | `routed`, `needs_review`, `clarify`, `emergency`, `redirect`, `split`, `resolved` |
| issue `status` | `open`, `assigned`, `in_progress`, `resolved` |
| `extraction_source` | `openai` (the AI read it) or `rules` (keyword rules, used when there is no key or the AI fails) |
| issue and item `category` | one of the 10 problem types in `GET /api/categories`, or `emergency` for an emergency no department covers (fire, medical, missing child, gas leak, collapse, violence, drowning); its `subcategory` is then the emergency type, such as `fire` |

## Citizen endpoints

| Method and path | What it does |
| --- | --- |
| `POST /api/drafts` | Start a complaint from text, a voice note and/or a photo (multipart form) |
| `POST /api/drafts/text` | Start a complaint from text (JSON) |
| `POST /api/drafts/{draft_id}/answer` | Answer the one follow-up question |
| `POST /api/drafts/{draft_id}/confirm` | Confirm the read-back and file; optionally add a phone number |
| `GET /api/track/{ticket_no}?k=CODE` | Status and timeline; needs the 6-character tracking code |
| `POST /api/track/{ticket_no}/feedback` | "Was it fixed?" A "no" reopens the issue |
| `POST /api/preview` | Instant chips while typing: keyword rules only, nothing saved, never calls the AI |
| `GET /api/places` | The place list for the place picker |

### Start a complaint

`POST /api/drafts/text`

```json
{"text": "Vinay Khand Gomti Nagar mein 3 din se paani nahi aa raha, ghar mein buzurg maa hain",
 "channel": "web", "lat": null, "lon": null}
```

`POST /api/drafts` takes the same fields as a multipart form, plus `audio` (a voice note) and `image` (a photo of
a written complaint). Voice and photo need the OpenAI key; without it the server answers 503 and the app asks
the citizen to type. The response then also has `input_kinds`, for example `["voice"]`.

Response (trimmed; captured from the offline engine):

```json
{
  "draft_id": "ced15b7a-…",
  "ticket_no": null,
  "status": "draft",
  "lane": "route",
  "priority": "P1",
  "language": "hi-Latn",
  "extraction_source": "rules",
  "text_masked": "Vinay Khand Gomti Nagar mein 3 din se paani nahi aa raha, ghar mein buzurg maa hain",
  "pii": [],
  "readback": {
    "items": [{
      "problem_hi": "पानी नहीं आ रहा", "problem_en": "Water outage",
      "place_hi": "विनय खंड, गोमती नगर", "place_en": "Vinay Khand, Gomti Nagar",
      "duration_days": 3.0, "vulnerable": ["elderly"], "vulnerable_hi": ["बुज़ुर्ग"],
      "office_en": "Jal Kal Vibhag, Lucknow Nagar Nigam", "office_hi": "जलकल विभाग, नगर निगम लखनऊ",
      "office_note_en": null, "office_note_hi": null, "lane": "route", "priority": "P1"
    }],
    "speak_hi": "हमने समझा: विनय खंड, गोमती नगर में पानी नहीं आ रहा, 3 दिन से। शिकायत जलकल विभाग, नगर निगम लखनऊ को भेजी जाएगी। क्या यह सही है?"
  },
  "emergency": null,
  "followup": null,
  "redirect": null,
  "complaint": {"…": "the full analysis: extraction with evidence quotes, place, triage reasons, route signals"}
}
```

- One complaint can hold several problems; `readback.items` has one entry per problem, in the order the citizen
  said them.
- `followup` is set when the lane is `clarify`:
  `{"field": "place", "hi": "यह समस्या कहाँ है? …", "en": "Where is this problem? …"}`.
- `emergency` is set for P0: `{"contacts": [{"number": "112", "label_en": "…", "label_hi": "…"}], …}`. An emergency
  is filed the moment it is recognised, so `ticket_no` is already set; confirming it later only adds a phone.
  Every emergency becomes an issue in the queue. One that no department covers (a fire, a missing child) is filed
  under the problem type `emergency` with the duty officer's desk (`duty_lko`) as its office, and is named by its
  type ("Fire", "आग") in the read-back and on every screen. Reports of the same emergency at the same place join
  one issue; one without a place gets an issue of its own.
- `redirect` is set when the complaint belongs elsewhere (a court case, a central matter, an employee's own
  service matter): it names the right channel. Filing it anyway needs `insist: true` at confirm.

### Answer the follow-up question

`POST /api/drafts/{draft_id}/answer` with `{"field": "place", "answer": "Aliganj"}`. The answer is added to the
complaint text ("जगह: Aliganj") and everything is analysed again. The response has the same shape as a new draft.

### Confirm and file

`POST /api/drafts/{draft_id}/confirm` with `{"insist": false, "phone": "9876543210"}` (both optional).
The phone must be a 10-digit Indian mobile number (a leading +91 or 0 is fine), otherwise 400.

```json
{
  "ticket_no": "ARZ-LKO-26-0028",
  "track_key": "ZW2NA6",
  "status": "filed",
  "items": [{
    "item_id": 30, "idx": 0, "status": "routed", "priority": "P1",
    "problem_en": "Water outage", "problem_hi": "पानी नहीं आ रहा", "place": "Vinay Khand, Gomti Nagar",
    "office": {"office_id": "jalkal_lko", "name_en": "Jal Kal Vibhag, Lucknow Nagar Nigam", "name_hi": "…",
               "short_en": "Jal Kal Vibhag", "department": "Nagar Nigam (Urban Development)",
               "helpline": "1533", "verified": true, "sla_days": 15, "source": "…", "note": null},
    "issue_id": "ISS-LKO-0001",
    "others_reported": 5
  }],
  "track_url": "http://localhost:8000/app/#/t/ARZ-LKO-26-0028?k=ZW2NA6",
  "message_hi": "Arzi: आपकी शिकायत ARZ-LKO-26-0028 दर्ज हो गई। …",
  "has_phone": true
}
```

`track_key` is derived from the ticket number with a secret (HMAC), never stored, so ticket numbers alone, which
are sequential, reveal nothing. `message_hi` is the text an SMS would carry; **no SMS is sent yet**.

### Track

`GET /api/track/ARZ-LKO-26-0028?k=ZW2NA6`

```json
{
  "ticket_no": "ARZ-LKO-26-0028",
  "status": "filed",
  "text_masked": "…",
  "items": [{"idx": 0, "status": "routed", "problem_en": "…", "problem_hi": "…", "place": "…",
             "office": {"…": "…"}, "issue_id": "ISS-LKO-0001"}],
  "events": [
    {"at": "2026-12-04T18:43:20", "en": "Complaint filed", "hi": "शिकायत दर्ज हुई", "kind": "filed"},
    {"at": "2026-12-04T18:43:20", "en": "Sent to Jal Kal Vibhag, Lucknow Nagar Nigam", "hi": "…", "kind": "routed"},
    {"at": "2026-12-04T18:43:20", "en": "6 complaints linked as one issue (ISS-LKO-0001)", "hi": "…", "kind": "linked"}
  ],
  "messages": [{"at": "2026-12-04T18:43:20", "kind": "ack", "channel": "sms-simulated", "text": "Arzi: आपकी शिकायत …"}],
  "resolved": false,
  "feedback": null
}
```

Event `kind` is `filed`, `emergency`, `routed`, `review`, `linked` or `reopened`, or the status an officer's
update set (`assigned`, `in_progress`, `resolved`). `messages` are the texts an SMS would have carried; their
channel says `sms-simulated` because nothing is sent yet. A wrong or missing code gives 403
`tracking code missing or wrong`.

### Feedback after resolution

`POST /api/track/{ticket_no}/feedback` with `{"k": "ZW2NA6", "resolved": false, "comment": "Still no water"}`.
Before any linked issue is resolved the answer is 409. The comment is masked before it is stored. A "no" reopens
every resolved issue of the complaint for everyone linked to it, and the console shows "Reopened by a citizen".

### Preview while typing

`POST /api/preview` with `{"text": "Telibagh mein bijli ka taar toot kar gir gaya hai"}`

```json
{
  "language": "hi-Latn",
  "issues": [{"category": "electricity", "subcategory": "hazard", "problem_hi": "बिजली का ख़तरा",
              "problem_en": "Electrical hazard",
              "place": {"name": "Telibagh", "name_hi": "तेलीबाग", "area_type": "urban", "kind": "locality", "score": 1.0},
              "duration_days": null, "vulnerable": [], "vulnerable_hi": [], "lane": "emergency", "priority": "P0"}],
  "emergency": {"contacts": [{"number": "112", "…": "…"}, {"number": "1912", "…": "…"}]},
  "pii_found": 0,
  "source": "rules"
}
```

Text shorter than 3 characters returns empty `issues`.

### Places

`GET /api/places` returns `[{"id", "name", "name_hi", "kind", "area_type", "demo"}]`, most specific first
(sectors and villages, then localities, blocks, the city). `demo: true` marks the three invented villages used by
the synthetic data. Villages imported from LGD (`python -m arzi.lgd`) have ids starting `lgd_`.

## Officer endpoints

All take the `X-Arzi-Officer` header described above.

| Method and path | What it does |
| --- | --- |
| `GET /api/queue` | `{issues, emergencies_without_place, stats, order_rule}`: issues ranked safety first, then people affected, vulnerable people and time open. Since v0.4.2 every emergency is an issue, so `emergencies_without_place` stays empty (kept so older consoles still work) |
| `GET /api/issues/{issue_id}` | One issue: members (masked), office with its source, why the complaints were linked (and which nearby issues were kept apart), updates, citizen feedback, a 4-hour series for the sparkline; for an emergency, `emergency_contacts`: the helplines its citizens were told to call |
| `POST /api/issues/{issue_id}/update` | `{"text": "…", "status": "assigned" \| "in_progress" \| "resolved"}`: one update reaches every linked citizen |
| `GET /api/review` | Complaints waiting for a person: top three offices, both signals (`p_model`, `p_knn`, `knn_top_share`), similar past decisions |
| `POST /api/review/{item_id}/decision` | `{"action": "route" \| "reroute" \| "split" \| "ask", "office_id", "category", "subcategory", "splits", "reason", "question"}`. The decision is also stored as a labelled example, so similar complaints route themselves next time |
| `POST /api/items/{item_id}/contact` | `{"reason": "…"}`: opens the sealed phone number; the reason and the officer's name go to the audit log |
| `GET /api/map?days=7` | `{issues, points}` for the map |
| `GET /api/audit?n=50` | `{chain_ok, entries}`: the hash-chained audit log and whether the chain verifies |

## Reference and admin

| Method and path | What it does |
| --- | --- |
| `GET /api/offices` | Every office: names, department, helpline, `verified`, `source` (where it was checked), `note` (what is still to confirm) |
| `GET /api/categories` | Categories with subcategories and the offices the routing table allows for each |
| `GET /api/health` | `{ok, llm, llm_model, embedder, district, counts, llm_stats}` |
| `POST /api/admin/reset` | Wipe the database (development only) |
| `POST /api/admin/seed-demo` | File the synthetic demo complaints |

Admin endpoints are on by default for the demo; set `ARZI_ALLOW_ADMIN=0` anywhere real.

## Not in the API yet

Said plainly so nobody builds on it: there is no SMS or WhatsApp sending, no officer login (only the shared
token), no IGRS (Jansunwai) integration, and no pagination on the queue (fine for a district demo, not for a state).

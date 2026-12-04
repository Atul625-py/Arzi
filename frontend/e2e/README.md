# Browser checks

Two Playwright scripts that drive the real apps with real clicks and fail if the page logs an error.

| Script | What it does |
| --- | --- |
| `check_console.py` | Officer console at desktop size: queue, search, an issue, posting an update, the map, review (open the sealed number with a reason, split panel, route), audit chain, the demo page (water outage, a missing place answered, a live wire, a court case), a Hindi officer name |
| `check_citizen.py` | Citizen app at phone size: privacy notice, typing with live chips, read-back, a bad then a good phone number, filing, tracking; an emergency with the phone added afterwards; the follow-up question answered from the place list; a redirect filed anyway; voice and photo without an AI key (the honest "please type" fallback); the officer resolves and the citizen says "not fixed", which reopens the issue; English; lookup by ticket and code; a wrong code; the console showing the reopened issue |

## Run

Once:

```
pip install playwright
python -m playwright install chromium
```

Then, from the repository root:

```
make browser-check        # or: frontend/e2e/run_checks.sh
```

The runner builds the two frontends if `dist/` is missing, starts the API on port 8000 with a fresh temporary
database, the demo seeded and rate limits off (`ARZI_RATE_LIMIT=0`, because the scripts file complaints faster
than a person), runs one script, stops the server, and repeats for the other. Screenshots go to
`frontend/e2e/shots/` (not committed).

To run a script against a server you started yourself: `ARZI_URL=http://localhost:8000 python frontend/e2e/check_citizen.py`.
Use a fresh database: both scripts change data (they route, resolve and reopen issues).

With `OPENAI_API_KEY` set, the citizen script skips the two no-key fallback steps; everything else is the same.
`letter.png` is a made-up letter used for the photo step.

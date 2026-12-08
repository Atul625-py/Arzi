"""Arzi HTTP API. Run: uvicorn arzi.api:app --reload --port 8000   (docs at /docs)"""
from __future__ import annotations

import logging
import os
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import unquote

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import partner as P
from .config import settings
from .llm import LLMError
from .service import ArziService, Conflict, Forbidden, NotFound

log = logging.getLogger('arzi.api')
svc: ArziService | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global svc
    svc = ArziService(settings)
    if os.environ.get('ARZI_SEED_DEMO') == '1' and not svc.health()['counts']['complaints']:
        svc.seed_demo()
    yield


app = FastAPI(title='Arzi API', version='0.6.0', lifespan=lifespan,
              description='Universal Intake, Triage & Routing Engine. All demo data is synthetic.')
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get('ARZI_CORS_ORIGINS', '*').split(','),
                   allow_methods=['*'], allow_headers=['*'])


def service() -> ArziService:
    assert svc is not None
    return svc


def _open_name(raw: str | None) -> str:
    """Open mode (ARZI_AUTH=open, development only): the officer types a name; ARZI_OFFICER_TOKEN, if set, is a
    shared token sent as token:name. The name is URL-encoded so it can be written in Hindi."""
    token = os.environ.get('ARZI_OFFICER_TOKEN')
    raw = raw or ''
    if not token:
        return unquote(raw.split(':', 1)[-1]) or 'officer'
    if not raw or raw.split(':', 1)[0] != token:
        raise HTTPException(401, 'officer token required')
    return (unquote(raw.split(':', 1)[1]) if ':' in raw else '') or 'officer'


def account(authorization: str | None = Header(default=None, description='(v0.5) Bearer <session token> from '
                                               'POST /api/login'),
            x_arzi_officer: str | None = Header(default=None, description='Open mode only (ARZI_AUTH=open, '
                                                'development): the officer name, URL-encoded')) -> dict:
    """Who is calling. With accounts (the default) this is the officer the session token belongs to; the role and
    office come from the account, never from the request."""
    if svc.s.auth_mode != 'accounts':
        return {'username': None, 'name': _open_name(x_arzi_officer), 'role': 'district', 'office_id': None,
                'demo': False}
    raw = (authorization or '').strip()
    acc = svc.account(raw[7:].strip() if raw.lower().startswith('bearer ') else '')
    if not acc:
        raise HTTPException(401, 'Log in first: the session is missing, has ended or has expired.',
                            headers={'WWW-Authenticate': 'Bearer'})
    return acc


def officer(acc: dict = Depends(account)) -> str:
    """The officer's name, for the audit log."""
    return acc['name']


def desk(x_arzi_desk: str | None = Header(default=None, description='(v0.5) For the district grievance cell: show '
                                      'one office (an office_id) as a view. A desk account always works at its own '
                                      'office, taken from the account.'),
         acc: dict = Depends(account)) -> str | None:
    value = (x_arzi_desk or '').strip()
    value = '' if value == 'district' else value
    if acc['role'] == 'desk':
        if value and value != acc['office_id']:
            raise HTTPException(403, f"This account works at the {acc['office_id']} desk; it cannot act as another desk.")
        return acc['office_id']
    if not value:
        return None
    if value not in svc.router.offices:
        raise HTTPException(400, f'unknown desk {value!r}: use an office_id from /api/offices, or leave it empty')
    return value


def acting(who: str = Depends(officer), office: str | None = Depends(desk)) -> tuple[str, str | None]:
    """The officer's name for the audit log, with the desk they acted from."""
    if not office:
        return who, None
    return f"{who} ({svc.router.offices[office].get('short_en', office)} desk)", office


def _run(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except NotFound as e:
        raise HTTPException(404, str(e))
    except Conflict as e:
        raise HTTPException(409, str(e))
    except Forbidden as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except LLMError as e:
        raise HTTPException(503, f'AI service unavailable: {e}. You can type the complaint instead.')


class RateLimit:
    """At most n requests per window seconds from one client address. In memory, so it resets on restart and
    applies per server process: enough to stop a stuck phone or a script from flooding the demo."""

    def __init__(self, n: int, window: float):
        self.n, self.window, self.hits, self.lock = n, window, defaultdict(deque), threading.Lock()

    def __call__(self, request: Request) -> None:
        if not settings.rate_limit:
            return
        key, t = (request.client.host if request.client else 'unknown'), time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and t - q[0] > self.window:
                q.popleft()
            if len(q) >= self.n:
                raise HTTPException(429, 'Too many requests from this device. Please wait a minute and try again.')
            q.append(t)


class PartnerRateLimit:
    """Calls per partner (not per address) per minute; a batch counts each complaint in it."""

    def __init__(self, window: float = 60):
        self.window, self.hits, self.lock = window, defaultdict(deque), threading.Lock()

    def check(self, name: str, n: int, weight: int = 1) -> None:
        if not settings.rate_limit:
            return
        t = time.monotonic()
        with self.lock:
            q = self.hits[name]
            while q and t - q[0] > self.window:
                q.popleft()
            if len(q) + weight > n:
                raise HTTPException(429, f'Rate limit: {n} complaints per minute for this API key. Try again in a minute.')
            q.extend([t] * weight)


limit_partner = PartnerRateLimit()


def partner_keys() -> dict[str, str]:
    """key -> partner name, from ARZI_PARTNER_KEYS ("name:key,name2:key2"). With none set, the demo key works,
    unless ARZI_PARTNER_DEMO_KEY=0."""
    keys = {}
    for part in (settings.partner_keys or '').split(','):
        if ':' in part:
            name, key = part.split(':', 1)
            if key.strip():
                keys[key.strip()] = name.strip() or 'partner'
    if not keys and settings.partner_demo_key:
        keys['arzi-demo-key'] = 'demo'
    return keys


def partner(x_arzi_key: str | None = Header(default=None, description='API key for systems that call Arzi')) -> str:
    import hmac as _hmac
    given = (x_arzi_key or '').strip()
    name = next((n for k, n in partner_keys().items() if given and _hmac.compare_digest(k, given)), None)
    if not name:
        raise HTTPException(401, 'X-Arzi-Key header missing or not recognised')
    return name


limit_drafts = RateLimit(10, 60)       # new complaints
limit_steps = RateLimit(30, 60)        # answering the question and confirming
limit_preview = RateLimit(90, 60)      # chips while typing (debounced by the app)
limit_feedback = RateLimit(10, 60)
limit_track = RateLimit(60, 60)
limit_login = RateLimit(10, 60)        # login attempts from one address


# ---------------------------------------------------------------- citizen
class TextDraft(BaseModel):
    text: str
    channel: str = 'web'
    lat: float | None = None
    lon: float | None = None


class Answer(BaseModel):
    field: str = 'place'
    answer: str


class Confirm(BaseModel):
    insist: bool = False
    phone: str | None = None


class QuestionAnswer(BaseModel):
    question_id: str
    answer: str                      # one of the question's option ids, or "skip"


class Preview(BaseModel):
    text: str
    lat: float | None = None
    lon: float | None = None


class FeedbackIn(BaseModel):
    k: str
    resolved: bool
    comment: str | None = None


@app.post('/api/drafts', tags=['citizen'], summary='Start a complaint from text, a voice note and/or a photo')
async def create_draft(text: str | None = Form(None), channel: str = Form('web'), lat: float | None = Form(None),
                       lon: float | None = Form(None), audio: UploadFile | None = File(None),
                       image: UploadFile | None = File(None), s: ArziService = Depends(service),
                       _: None = Depends(limit_drafts)):
    parts, kinds = [], []
    if audio is not None:
        parts.append(_run(s.transcribe, await audio.read(), audio.filename or 'note.webm'))
        kinds.append('voice')
    if image is not None:
        parts.append(_run(s.read_image, await image.read(), image.content_type))
        kinds.append('photo')
    if text and text.strip():
        parts.append(text)
        kinds.append('text')
    if not parts:
        raise HTTPException(400, 'send text, audio or image')
    ch = channel if channel != 'web' or len(kinds) != 1 else {'voice': 'voice', 'photo': 'photo'}.get(kinds[0], 'web')
    out = _run(s.create_draft, '\n'.join(parts), channel=ch, lat=lat, lon=lon)
    out['input_kinds'] = kinds
    return out


@app.post('/api/drafts/text', tags=['citizen'], summary='Start a complaint from text (JSON)')
def create_text_draft(body: TextDraft, s: ArziService = Depends(service), _: None = Depends(limit_drafts)):
    return _run(s.create_draft, body.text, channel=body.channel, lat=body.lat, lon=body.lon)


@app.post('/api/drafts/{draft_id}/answer', tags=['citizen'], summary='Answer the follow-up question')
def answer(draft_id: str, body: Answer, s: ArziService = Depends(service), _: None = Depends(limit_steps)):
    return _run(s.answer_draft, draft_id, body.field, body.answer)


@app.post('/api/drafts/{draft_id}/question', tags=['citizen'],
          summary="Answer Arzi's question with a button (or skip it); the complaint is read again with the answer")
def answer_question(draft_id: str, body: QuestionAnswer, s: ArziService = Depends(service),
                    _: None = Depends(limit_steps)):
    return _run(s.answer_question, draft_id, body.question_id, body.answer)


@app.post('/api/drafts/{draft_id}/confirm', tags=['citizen'], summary='Confirm the read-back and file the complaint')
def confirm(draft_id: str, body: Confirm | None = None, s: ArziService = Depends(service),
            _: None = Depends(limit_steps)):
    return _run(s.confirm_draft, draft_id, insist=bool(body and body.insist), phone=body.phone if body else None)


@app.get('/api/track/{ticket_no}', tags=['citizen'], summary='Complaint status and timeline (needs the tracking code)')
def track(ticket_no: str, k: str | None = Query(None, description='6-character tracking code from the SMS'),
          s: ArziService = Depends(service), _: None = Depends(limit_track)):
    return _run(s.track, ticket_no, k)


@app.post('/api/track/{ticket_no}/feedback', tags=['citizen'], summary='Was it fixed? A "no" reopens the issue')
def feedback(ticket_no: str, body: FeedbackIn, s: ArziService = Depends(service), _: None = Depends(limit_feedback)):
    return _run(s.feedback, ticket_no, body.k, body.resolved, body.comment)


@app.post('/api/preview', tags=['citizen'], summary='Instant chips while typing (keyword rules only, nothing saved)')
def preview(body: Preview, s: ArziService = Depends(service), _: None = Depends(limit_preview)):
    return _run(s.preview, body.text, body.lat, body.lon)


@app.get('/api/places', tags=['reference'], summary='Places for the citizen app\'s place picker')
def places(s: ArziService = Depends(service)):
    return s.places()


# ---------------------------------------------------------------- officers
class UpdateBody(BaseModel):
    text: str
    status: str = 'in_progress'


class Decision(BaseModel):
    action: str                      # route | reroute | split | ask
    office_id: str | None = None
    category: str | None = None
    subcategory: str | None = None
    splits: list[dict] | None = None   # [{category, subcategory, office_id, text?}]
    reason: str = ''
    question: str | None = None


class ContactRequest(BaseModel):
    reason: str


class IncidentDecision(BaseModel):
    action: str                      # confirm | reject
    reason: str = ''                 # required to reject


class TransferBody(BaseModel):
    office_id: str = Field(..., description='The office it belongs to (an office_id from /api/offices)')
    reason: str = Field(..., min_length=1, description='Why it belongs there (at least 10 characters); logged')


class ClearEmergency(BaseModel):
    reason: str                      # at least 10 characters; kept in the audit log, not shown to citizens


class LoginBody(BaseModel):
    username: str = Field(..., min_length=1, max_length=32)
    password: str = Field(..., min_length=1, max_length=200)


@app.post('/api/login', tags=['officer'], summary='(v0.5) Log in as an officer; returns a session token that expires')
def login(body: LoginBody, s: ArziService = Depends(service), _: None = Depends(limit_login)):
    if s.s.auth_mode != 'accounts':
        raise HTTPException(400, 'logins are off: this server runs in open mode (ARZI_AUTH=open, development only)')
    try:
        return s.login(body.username, body.password)
    except Forbidden as e:
        raise HTTPException(401, str(e)) from None


@app.get('/api/me', tags=['officer'], summary='(v0.5) The logged-in officer: name, role and office')
def me(acc: dict = Depends(account), s: ArziService = Depends(service)):
    return {**acc, 'auth': s.s.auth_mode}


@app.post('/api/logout', tags=['officer'], summary='(v0.5) End this officer\'s sessions')
def logout(acc: dict = Depends(account), s: ArziService = Depends(service)):
    if acc.get('username'):
        s.logout(acc['username'])
    return {'ok': True}


@app.get('/api/queue', tags=['officer'], summary='Issues ranked by priority')
def queue(s: ArziService = Depends(service), who: str = Depends(officer), office: str | None = Depends(desk)):
    return s.queue(desk=office)


@app.get('/api/issues/{issue_id}', tags=['officer'])
def issue(issue_id: str, s: ArziService = Depends(service), who: str = Depends(officer)):
    return _run(s.issue_detail, issue_id)


@app.post('/api/issues/{issue_id}/update', tags=['officer'], summary='Post one update to every linked citizen')
def issue_update(issue_id: str, body: UpdateBody, s: ArziService = Depends(service),
                 actor: tuple = Depends(acting)):
    return _run(s.post_update, issue_id, actor[0], body.text, body.status, desk=actor[1])


@app.post('/api/issues/{issue_id}/clear-emergency', tags=['officer'],
          summary='A person decides it is not an emergency (reason required, logged); it stays urgent (P1)')
def clear_emergency(issue_id: str, body: ClearEmergency, s: ArziService = Depends(service),
                    actor: tuple = Depends(acting)):
    return _run(s.clear_emergency, issue_id, actor[0], body.reason, desk=actor[1])


@app.post('/api/issues/{issue_id}/transfer', tags=['officer'],
          summary="'Not our department': move an issue to the office it belongs to (reason required, logged)")
def transfer(issue_id: str, body: TransferBody, s: ArziService = Depends(service), actor: tuple = Depends(acting)):
    return _run(s.transfer_issue, issue_id, actor[0], body.office_id, body.reason, desk=actor[1])


@app.get('/api/alerts', tags=['officer'],
         summary='For the nodal officer: issues moved between departments twice or more, overdue, due soon or reopened')
def alerts(s: ArziService = Depends(service), who: str = Depends(officer), office: str | None = Depends(desk)):
    return s.alerts(desk=office)


@app.get('/api/analytics', tags=['officer'], summary='Per office: open, overdue, resolved, time to resolve, reopened, transfers')
def analytics(days: int = Query(14, ge=1, le=90), s: ArziService = Depends(service), who: str = Depends(officer),
              office: str | None = Depends(desk)):
    return s.analytics(days, desk=office)


@app.get('/api/incidents', tags=['officer'],
         summary='Suggested incidents: open issues, often in different departments, that may be connected')
def incidents(status: str = Query('open', description='open (suggested or confirmed), suggested, confirmed, rejected or all'),
              s: ArziService = Depends(service), who: str = Depends(officer), office: str | None = Depends(desk)):
    return s.incidents(status, desk=office)


@app.post('/api/incidents/{incident_id}/decision', tags=['officer'],
          summary='Confirm or reject a suggested incident (a reason is needed to reject); issues are never merged')
def incident_decision(incident_id: str, body: IncidentDecision, s: ArziService = Depends(service),
                      actor: tuple = Depends(acting)):
    return _run(s.decide_incident, incident_id, actor[0], body.action, body.reason, desk=actor[1])


@app.get('/api/review', tags=['officer'], summary='Complaints waiting for a person to choose the office')
def review(s: ArziService = Depends(service), who: str = Depends(officer)):
    return s.review_queue()


@app.post('/api/review/{item_id}/decision', tags=['officer'], summary='Route, re-route, split or ask; the system learns from it')
def decide(item_id: int, body: Decision, s: ArziService = Depends(service), actor: tuple = Depends(acting)):
    return _run(s.review_decision, item_id, body.action, actor[0], office_id=body.office_id, category=body.category,
                subcategory=body.subcategory, splits=body.splits, reason=body.reason, question=body.question,
                desk=actor[1])


@app.post('/api/items/{item_id}/contact', tags=['officer'], summary='Open sealed contact details (reason required, logged)')
def contact(item_id: int, body: ContactRequest, s: ArziService = Depends(service), actor: tuple = Depends(acting)):
    return _run(s.open_contact, item_id, actor[0], body.reason, desk=actor[1])


@app.get('/api/map', tags=['officer'])
def map_data(days: float = 7, s: ArziService = Depends(service), who: str = Depends(officer),
             office: str | None = Depends(desk)):
    return s.map_data(days, desk=office)


@app.get('/api/audit', tags=['officer'])
def audit_log(n: int = 50, s: ArziService = Depends(service), who: str = Depends(officer)):
    return s.audit_tail(n)


# ---------------------------------------------------------------- Arzi as an engine for existing systems (v0.5)
@app.post('/api/v1/analyze', tags=['integration'],
          summary="Read a complaint another system already holds: office, rule, priority, emergency, the question worth asking",
          description='Stateless: nothing about the complaint is stored except the masked response for 24 hours, so a '
                      'repeated call (same key, reference and content) returns the same answer. Send answers to '
                      "Arzi's question in `answers`, with the same external_reference.")
def analyze(body: P.AnalyzeRequest, s: ArziService = Depends(service), who: str = Depends(partner)):
    limit_partner.check(who, settings.partner_rate_per_min)
    return _run(P.analyze_once, s, body, who)


@app.post('/api/v1/analyze/batch', tags=['integration'], summary=f'Up to {P.MAX_BATCH} complaints in one call (old records, imports)')
def analyze_batch(body: P.BatchRequest, s: ArziService = Depends(service), who: str = Depends(partner)):
    limit_partner.check(who, settings.partner_rate_per_min, weight=len(body.items))
    results = []
    for req in body.items:
        try:
            results.append(P.analyze_once(s, req, who))
        except (ValueError, LLMError) as e:
            results.append({'external_reference': req.external_reference, 'error': str(e)})
    return {'api_version': P.API_VERSION, 'count': len(results), 'results': results}


@app.get('/api/v1/handoff/{ticket_no}', tags=['integration'],
         summary='A complaint filed in Arzi, as a record another system can import (masked, no contact details)')
def handoff(ticket_no: str, s: ArziService = Depends(service), who: str = Depends(partner)):
    limit_partner.check(who, settings.partner_rate_per_min)
    return _run(P.handoff, s, ticket_no)


# ---------------------------------------------------------------- reference and admin
@app.get('/api/offices', tags=['reference'])
def offices(s: ArziService = Depends(service)):
    return s.offices()


@app.get('/api/categories', tags=['reference'])
def categories(s: ArziService = Depends(service)):
    return s.categories()


def _admin_tools_on() -> bool:
    """Reset and seed are for rehearsals. ARZI_ALLOW_ADMIN=0 turns them off, as on a public server where the demo
    accounts' password is printed on the login page."""
    return os.environ.get('ARZI_ALLOW_ADMIN', '1') == '1'


@app.get('/api/health', tags=['admin'])
def health(s: ArziService = Depends(service)):
    return {**s.health(), 'admin_tools': _admin_tools_on()}


def _admin_allowed(acc: dict = Depends(account)):
    if not _admin_tools_on():
        raise HTTPException(403, 'Loading and clearing demo data are turned off on this server (ARZI_ALLOW_ADMIN=0).')
    if acc['role'] not in ('district', 'admin'):
        raise HTTPException(403, 'only the district grievance cell can reset or seed the demo')


@app.post('/api/admin/reset', tags=['admin'], summary='Wipe the database (development only)')
def reset(s: ArziService = Depends(service), _=Depends(_admin_allowed)):
    s.reset()
    return {'ok': True}


@app.post('/api/admin/seed-demo', tags=['admin'], summary='File the synthetic demo complaints')
def seed_demo(s: ArziService = Depends(service), _=Depends(_admin_allowed)):
    return s.seed_demo()


# ---------------------------------------------------------------- the two front ends, once built
# cd frontend/console && npm run build   -> officers at http://localhost:8000/console/
# cd frontend/citizen && npm run build   -> citizens at http://localhost:8000/app/   (restart the API after building)
CONSOLE_DIST = Path(__file__).resolve().parents[2] / 'frontend' / 'console' / 'dist'
CITIZEN_DIST = Path(__file__).resolve().parents[2] / 'frontend' / 'citizen' / 'dist'
PARTNER_DIR = Path(__file__).resolve().parents[2] / 'frontend' / 'partner'   # a simulated portal; no build step


@app.get('/', include_in_schema=False)
def root():
    return RedirectResponse('/console/' if CONSOLE_DIST.exists() else '/docs')


if CONSOLE_DIST.exists():
    app.mount('/console', StaticFiles(directory=CONSOLE_DIST, html=True), name='console')
if CITIZEN_DIST.exists():
    app.mount('/app', StaticFiles(directory=CITIZEN_DIST, html=True), name='citizen')
if PARTNER_DIR.exists():
    app.mount('/partner', StaticFiles(directory=PARTNER_DIR, html=True), name='partner')

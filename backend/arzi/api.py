"""Arzi HTTP API. Run: uvicorn arzi.api:app --reload --port 8000   (docs at /docs)"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import unquote

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import settings
from .llm import LLMError
from .service import ArziService, Conflict, NotFound

log = logging.getLogger('arzi.api')
svc: ArziService | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global svc
    svc = ArziService(settings)
    if os.environ.get('ARZI_SEED_DEMO') == '1' and not svc.health()['counts']['complaints']:
        svc.seed_demo()
    yield


app = FastAPI(title='Arzi API', version='0.1.0', lifespan=lifespan,
              description='Universal Intake, Triage & Routing Engine. All demo data is synthetic.')
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get('ARZI_CORS_ORIGINS', '*').split(','),
                   allow_methods=['*'], allow_headers=['*'])


def service() -> ArziService:
    assert svc is not None
    return svc


def officer(x_arzi_officer: str | None = Header(default=None)) -> str:
    """Optional shared token for officer endpoints (set ARZI_OFFICER_TOKEN). Header value: name, or token:name
    when a token is set. The name is URL-encoded so it can be written in Hindi."""
    token = os.environ.get('ARZI_OFFICER_TOKEN')
    raw = x_arzi_officer or ''
    if not token:
        return unquote(raw.split(':', 1)[-1]) or 'officer'
    if not raw or raw.split(':', 1)[0] != token:
        raise HTTPException(401, 'officer token required')
    return (unquote(raw.split(':', 1)[1]) if ':' in raw else '') or 'officer'


def _run(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except NotFound as e:
        raise HTTPException(404, str(e))
    except Conflict as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except LLMError as e:
        raise HTTPException(503, f'AI service unavailable: {e}. You can type the complaint instead.')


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


@app.post('/api/drafts', tags=['citizen'], summary='Start a complaint from text, a voice note and/or a photo')
async def create_draft(text: str | None = Form(None), channel: str = Form('web'), lat: float | None = Form(None),
                       lon: float | None = Form(None), audio: UploadFile | None = File(None),
                       image: UploadFile | None = File(None), s: ArziService = Depends(service)):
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
def create_text_draft(body: TextDraft, s: ArziService = Depends(service)):
    return _run(s.create_draft, body.text, channel=body.channel, lat=body.lat, lon=body.lon)


@app.post('/api/drafts/{draft_id}/answer', tags=['citizen'], summary='Answer the follow-up question')
def answer(draft_id: str, body: Answer, s: ArziService = Depends(service)):
    return _run(s.answer_draft, draft_id, body.field, body.answer)


@app.post('/api/drafts/{draft_id}/confirm', tags=['citizen'], summary='Confirm the read-back and file the complaint')
def confirm(draft_id: str, body: Confirm | None = None, s: ArziService = Depends(service)):
    return _run(s.confirm_draft, draft_id, insist=bool(body and body.insist))


@app.get('/api/track/{ticket_no}', tags=['citizen'], summary='Complaint status and timeline')
def track(ticket_no: str, s: ArziService = Depends(service)):
    return _run(s.track, ticket_no)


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


@app.get('/api/queue', tags=['officer'], summary='Issues ranked by priority')
def queue(s: ArziService = Depends(service), who: str = Depends(officer)):
    return s.queue()


@app.get('/api/issues/{issue_id}', tags=['officer'])
def issue(issue_id: str, s: ArziService = Depends(service), who: str = Depends(officer)):
    return _run(s.issue_detail, issue_id)


@app.post('/api/issues/{issue_id}/update', tags=['officer'], summary='Post one update to every linked citizen')
def issue_update(issue_id: str, body: UpdateBody, s: ArziService = Depends(service), who: str = Depends(officer)):
    return _run(s.post_update, issue_id, who, body.text, body.status)


@app.get('/api/review', tags=['officer'], summary='Complaints waiting for a person to choose the office')
def review(s: ArziService = Depends(service), who: str = Depends(officer)):
    return s.review_queue()


@app.post('/api/review/{item_id}/decision', tags=['officer'], summary='Route, re-route, split or ask; the system learns from it')
def decide(item_id: int, body: Decision, s: ArziService = Depends(service), who: str = Depends(officer)):
    return _run(s.review_decision, item_id, body.action, who, office_id=body.office_id, category=body.category,
                subcategory=body.subcategory, splits=body.splits, reason=body.reason, question=body.question)


@app.post('/api/items/{item_id}/contact', tags=['officer'], summary='Open sealed contact details (reason required, logged)')
def contact(item_id: int, body: ContactRequest, s: ArziService = Depends(service), who: str = Depends(officer)):
    return _run(s.open_contact, item_id, who, body.reason)


@app.get('/api/map', tags=['officer'])
def map_data(days: float = 7, s: ArziService = Depends(service), who: str = Depends(officer)):
    return s.map_data(days)


@app.get('/api/audit', tags=['officer'])
def audit_log(n: int = 50, s: ArziService = Depends(service), who: str = Depends(officer)):
    return s.audit_tail(n)


# ---------------------------------------------------------------- reference and admin
@app.get('/api/offices', tags=['reference'])
def offices(s: ArziService = Depends(service)):
    return s.offices()


@app.get('/api/categories', tags=['reference'])
def categories(s: ArziService = Depends(service)):
    return s.categories()


@app.get('/api/health', tags=['admin'])
def health(s: ArziService = Depends(service)):
    return s.health()


def _admin_allowed():
    if os.environ.get('ARZI_ALLOW_ADMIN', '1') != '1':
        raise HTTPException(403, 'admin endpoints disabled')


@app.post('/api/admin/reset', tags=['admin'], summary='Wipe the database (development only)')
def reset(s: ArziService = Depends(service), _=Depends(_admin_allowed)):
    s.reset()
    return {'ok': True}


@app.post('/api/admin/seed-demo', tags=['admin'], summary='File the synthetic demo complaints')
def seed_demo(s: ArziService = Depends(service), _=Depends(_admin_allowed)):
    return s.seed_demo()


# ---------------------------------------------------------------- the officer console, once built
# cd frontend/console && npm run build   -> served at http://localhost:8000/console/ (restart the API after building)
CONSOLE_DIST = Path(__file__).resolve().parents[2] / 'frontend' / 'console' / 'dist'


@app.get('/', include_in_schema=False)
def root():
    return RedirectResponse('/console/' if CONSOLE_DIST.exists() else '/docs')


if CONSOLE_DIST.exists():
    app.mount('/console', StaticFiles(directory=CONSOLE_DIST, html=True), name='console')

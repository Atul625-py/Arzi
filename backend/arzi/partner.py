"""Arzi as an engine for existing government systems (v0.5): POST /api/v1/analyze.

An existing portal, helpline or department system sends a complaint it already holds and gets back Arzi's reading:
the problems, the office with the responsibility rule and its source, the priority and why, emergency guidance,
the one question worth asking the citizen, the masked text and the words behind each fact. The calling system stays
the system of record and decides what to do with the answer.

It is the same stateless analysis the citizen app uses (pipeline.Engine.analyse); nothing about the complaint is
stored, except the masked response for 24 hours so that a repeated call (same partner, same reference, same content)
returns the same answer without being analysed again."""
from __future__ import annotations

import hashlib
import json
from datetime import timedelta

from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from . import questions as Q
from .cluster import find_best
from .config import DATA_DIR
from .prompts import PROMPT_VERSION
from .store import Item, PartnerRequest, now

API_VERSION = '1.0'
REPLAY_HOURS = 24
MAX_BATCH = 50
POLICY_FILES = ('routing.yaml', 'offices.yaml', 'emergency.yaml', 'questions.yaml', 'categories.yaml', 'scope.yaml')


def policy_version() -> str:
    """A fingerprint of the rule files: changes whenever a rule, office, safety phrase or question changes, so a
    partner can tell which rules produced an answer."""
    h = hashlib.sha256()
    for name in POLICY_FILES:
        h.update((DATA_DIR / name).read_bytes())
    return h.hexdigest()[:12]


class PartnerLocation(BaseModel):
    district: str | None = Field(None, max_length=48)
    place: str | None = Field(None, max_length=120, description='A place name the calling system already knows')
    lat: float | None = None
    lon: float | None = None


class AnalyzeRequest(BaseModel):
    external_reference: str = Field(..., min_length=1, max_length=64, description="The calling system's own id")
    source: str = Field('partner_portal', max_length=48)
    complaint: str = Field(..., min_length=3, max_length=5000)
    language: str | None = Field(None, max_length=12, description='A hint only; Arzi detects the language itself')
    location: PartnerLocation | None = None
    answers: dict[str, str] = Field(default_factory=dict, description="Answers to Arzi's questions, keyed as asked")


class BatchRequest(BaseModel):
    items: list[AnalyzeRequest] = Field(..., min_length=1, max_length=MAX_BATCH)


def request_hash(req: AnalyzeRequest) -> str:
    body = req.model_dump(exclude={'external_reference'})
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _office(svc, oid: str | None) -> dict | None:
    o = svc._office(oid)
    if not o:
        return None
    return {k: o[k] for k in ('office_id', 'name_en', 'name_hi', 'department', 'helpline', 'verified', 'source', 'note')}


def _duplicate(svc, db, p) -> dict | None:
    """An open issue this complaint would join (read only: nothing is filed)."""
    x, place = p.extraction, p.place
    if not x.category or place.area_type not in ('urban', 'rural'):
        return None
    item = Item(category=x.category, subcategory=x.subcategory, place_name=place.name, area_type=place.area_type,
                lat=place.lat, lon=place.lon, extraction=x.model_dump(), knn_text=x.summary_en)
    vec = svc.engine.embedder.embed_one(x.summary_en or '')
    best, sim = find_best(db, item, vec, svc.s, svc.engine.embedder.name)
    merge_t, hint_t = svc.s.cluster_thresholds.get(svc.engine.embedder.name, (0.8, 0.7))
    if best is None or sim < hint_t:
        return None
    return {'issue_id': best.id, 'similarity': round(sim, 3), 'member_count': best.member_count,
            'would_join': sim >= merge_t}


def analyze(svc, req: AnalyzeRequest, partner: str) -> dict:
    """Read one complaint the way the citizen app does, without filing anything."""
    loc = req.location or PartnerLocation()
    text = req.complaint.strip()
    if loc.place and loc.place.strip():
        text = f'{text}\nजगह: {loc.place.strip()}'
    a = svc.engine.analyse(text, 'partner', loc.lat, loc.lon, answers=req.answers or {})
    pc = a.complaint
    other_district = bool(loc.district and loc.district.strip().lower() != svc.s.district.lower())

    problems = []
    with svc.Session() as db:
        for n, p in enumerate(pc.issues):
            x, tri, route = p.extraction, p.triage, p.route
            oid = route.chosen.office_id if route.chosen else None
            if tri.lane == 'emergency':
                oid = oid or svc._emergency_office(p)
            suggested = oid or (route.top3[0].office_id if route.top3 else None)
            missing = [f for f in (route.rule or {}).get('depends_on', [])]
            if tri.followup:
                missing.append(tri.followup['field'])
            problems.append({
                'index': n, 'category': x.category, 'subcategory': x.subcategory,
                'label_en': svc._problem(x, tri), 'label_hi': svc._problem(x, tri, hindi=True),
                'lane': tri.lane, 'priority': tri.priority, 'priority_reasons': tri.reasons,
                'suggested_office': _office(svc, suggested),
                'routes_automatically': bool(route.auto) and tri.lane == 'route' and not other_district,
                'checks': route.checks,
                'alternatives': [{'office_id': o.office_id, 'name_en': o.office_name, 'reason': o.reason}
                                 for o in route.top3 if o.office_id != suggested][:2],
                'rule': route.rule, 'confidence': route.confidence,
                'signals_agree': bool((route.signals or {}).get('agree')), 'routing_reason': route.reason,
                'place': {'name': p.place.name, 'area_type': p.place.area_type, 'lgd_code': p.place.lgd_code,
                          'score': round(p.place.score, 2)},
                'facts': {'duration_days': x.duration_days, 'scale': x.scale, 'vulnerable': x.vulnerable,
                          'road_type': x.road_type},
                'evidence': [e.model_dump() for e in x.evidence],
                'safety': tri.safety,
                'missing_information': missing,
                'redirect': tri.redirect,
                'possible_duplicate_of': _duplicate(svc, db, p) if tri.lane in ('route', 'review') else None,
            })

    # the one question worth asking the citizen, if any (the same rules as the citizen app)
    question = None
    answered = req.answers or {}
    if pc.lane != 'emergency' and Q.asked_count(answered) < Q.MAX_QUESTIONS:
        for p in pc.issues:
            if p.triage.ask and p.triage.ask not in answered:
                if p.triage.ask == 'danger_now':
                    question = Q.payload('danger_now', **svc._question_why(p, p.triage.safety or {}))
                else:
                    why = p.triage.ask_why or {}
                    question = Q.payload(p.triage.ask, why.get('en'), why.get('hi'), area=p.place.area_type)
                    question['effects'] = p.triage.ask_effects
                break
    if question is None and pc.lane == 'clarify':
        f = next((p.triage.followup for p in pc.issues if p.triage.followup), None)
        if f:
            question = {'id': f['field'], 'question': f['field'], 'free_text': True, 'text_hi': f['hi'], 'text_en': f['en'],
                        'options': [], 'how_to_answer': 'Send the answer as location.place (for a place) or add it '
                                                        'to the complaint text, with the same external_reference.'}

    lanes = [p['lane'] for p in problems]
    reasons = []
    if 'emergency' in lanes:
        decision = 'safety_alert'
    elif question is not None:
        decision = 'clarification_required'
    elif lanes and all(lane == 'redirect' for lane in lanes):
        decision = 'redirect'
    elif other_district or any(lane in ('review', 'clarify') for lane in lanes):
        decision = 'human_review'
    else:
        decision = 'auto_route'
    if other_district:
        reasons.append(f'This Arzi deployment covers {svc.s.district}; {loc.district} is not configured, so a person must route it')

    emergency = None
    em = svc._emergency_info(pc)
    if em:
        emergency = {'type': em['type'], 'label_en': svc.lex.emergency_label(em['type']),
                     'label_hi': svc.lex.emergency_label(em['type'], hindi=True), 'contacts': em['contacts'],
                     'guidance_en': f"Tell the citizen to call {' or '.join(c['number'] for c in em['contacts'])} now.",
                     'guidance_hi': f"नागरिक से अभी {' या '.join(c['number'] for c in em['contacts'])} पर कॉल करने को कहें।",
                     'reasons': em['reasons'],
                     'duty_alert': 'Not sent: this API only advises. The calling system decides who is alerted.'}

    llm = svc.engine.llm
    return {
        'api_version': API_VERSION, 'policy_version': policy_version(),
        'engine': {'extractor': pc.extraction_source, 'llm_model': svc.s.llm_model if pc.extraction_source == 'llm' else None,
                   'prompt': PROMPT_VERSION if pc.extraction_source == 'llm' else None,
                   'embedder': svc.engine.embedder.name, 'ai_available': llm.available},
        'external_reference': req.external_reference, 'source': req.source, 'partner': partner,
        'decision': decision, 'human_review_required': decision in ('human_review', 'safety_alert'),
        'reasons': reasons, 'language': pc.language, 'masked_text': pc.text_masked, 'redactions': pc.pii,
        'emergency': emergency, 'problems': problems, 'question': question, 'answers_applied': answered,
        'notes': a.notes, 'processed_at': now().isoformat(timespec='seconds'), 'stored': False,
    }


def analyze_once(svc, req: AnalyzeRequest, partner: str) -> dict:
    """Repeat-safe: the same partner, reference and content within 24 hours returns the stored answer."""
    h = request_hash(req)
    t = now()
    with svc.lock, svc.Session() as db:
        db.execute(delete(PartnerRequest).where(PartnerRequest.created_at < t - timedelta(hours=REPLAY_HOURS)))
        prev = db.scalars(select(PartnerRequest).where(PartnerRequest.partner == partner,
                                                       PartnerRequest.external_reference == req.external_reference)
                          .order_by(PartnerRequest.id)).all()
        same = next((r for r in prev if r.request_hash == h), None)
        if same:
            db.commit()
            return {**same.response, 'idempotent_replay': True}
        out = analyze(svc, req, partner)
        out.update({'idempotent_replay': False, 'revision': len(prev) + 1,
                    'stored': f'The masked response only, for {REPLAY_HOURS} hours, so repeats are safe'})
        db.add(PartnerRequest(partner=partner, external_reference=req.external_reference, request_hash=h, response=out))
        db.commit()
        return out


def handoff(svc, ticket: str) -> dict:
    """A complaint filed through Arzi's own app, as a record another system can import. No personal details:
    the text is masked and the sealed phone number is not included."""
    from .service import NotFound   # noqa: F401  (raised by _get_complaint)
    with svc.Session() as db:
        c = svc._get_complaint(db, ticket=ticket)
        items = []
        for it in c.items:
            o = _office(svc, it.office_id)
            items.append({'index': it.idx, 'status': it.status, 'priority': it.priority, 'category': it.category,
                          'subcategory': it.subcategory, 'label_en': svc._label(it.category, it.subcategory),
                          'place': it.place_name, 'area_type': it.area_type, 'office': o,
                          'rule': (it.route or {}).get('rule'), 'issue_id': it.issue_id,
                          'issue_status': it.issue.status if it.issue else None,
                          'reasons': (it.triage or {}).get('reasons', [])})
        return {'api_version': API_VERSION, 'policy_version': policy_version(), 'external_reference': c.ticket_no,
                'source': 'arzi', 'filed_at': c.filed_at.isoformat(timespec='seconds') if c.filed_at else None,
                'status': c.status, 'channel': c.channel, 'language': c.language, 'masked_text': c.text_masked,
                'redactions': (c.payload or {}).get('pii', []), 'problems': items,
                'asked': (c.payload or {}).get('asked') or [], 'contact': 'Sealed in Arzi; not exported'}

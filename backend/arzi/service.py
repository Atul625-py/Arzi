"""Service layer: everything that touches the database. The API is a thin wrapper around this class."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import threading
import uuid
import logging
import secrets
from datetime import datetime, timedelta

import numpy as np
from sqlalchemy import func, select

from .cluster import BIG_ISSUE, attach, detach, find_best, issue_priority, own_priority
from .config import DATA_DIR, Settings, settings as default_settings
from .insights import (ETA_MIN_RESOLVED, ETA_WINDOW_DAYS, NEARBY_DAYS, age_reason, aged_priority, km_quantiles,
                       span_en)
from .pii import mask
from .pipeline import Engine
from . import incidents as INC
from . import questions as Q
from .prompts import PROMPT_VERSION
from .schemas import ProcessedComplaint
from .store import (AuditLog, Complaint, Example, Feedback, Incident, Issue, IssueUpdate, Item, Message, Officer, ReviewEvent, VaultEntry,
                    audit, make_session_factory, now, verify_audit_chain)
from .triage import ORDER, VULNERABLE_HI

ACTIVE_ISSUE = ('open', 'assigned', 'in_progress')


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


class Forbidden(Exception):
    pass


MOBILE = re.compile(r'^(?:\+?91|0)?([6-9]\d{9})$')
VAULT_TYPES = {'PHONE'}     # the only identifier Arzi keeps (sealed), because an officer may need to call back.
                            # Aadhaar, PAN and e-mail are masked in the text and never stored (data minimisation).
EMERGENCY_CAT = 'emergency'   # problem type given to emergencies no department category covers (fire, missing child)
DUTY_OFFICE = 'duty_lko'      # their office: the duty officer's desk (the alert itself is simulated in the MVP)


def _iso(d: datetime | None) -> str | None:
    return d.isoformat(timespec='seconds') if d else None


class ArziService:
    def __init__(self, settings: Settings = default_settings, llm_client=None):
        self.s = settings
        self.engine = Engine(settings, llm_client)
        self.lex = self.engine.lex
        self.router = self.engine.router
        self.Session, self.db = make_session_factory(settings.db_url)
        self.fernet = self._vault()
        self.lock = threading.RLock()
        with self.Session() as db:
            if not db.scalar(select(func.count(Example.id))):
                for line in (DATA_DIR / 'seed_examples.jsonl').read_text(encoding='utf-8').splitlines():
                    if line.strip():
                        e = json.loads(line)
                        db.add(Example(text=e['text'], category=e['category'], subcategory=e.get('subcategory'),
                                       office_id=e.get('office_id'), area_type=e.get('area_type'), source='seed'))
                db.commit()
            examples = [e.as_dict() for e in db.scalars(select(Example).where(Example.active))]
        self.engine.memory.load(examples)
        self._accounts_setup()
        self._link_orphan_emergencies()
        self._minimise_vault()
        self._last_purge = None
        self.purge_expired_contacts()

    # ================================================================ helpers
    def _vault(self):
        from cryptography.fernet import Fernet
        key = self.s.vault_key
        if not key:
            p = self.s.cache_dir / 'vault.key'     # development only; set ARZI_VAULT_KEY in any real deployment
            p.parent.mkdir(parents=True, exist_ok=True)
            if not p.exists():
                p.write_text(Fernet.generate_key().decode())
            key = p.read_text().strip()
        self._secret = key.encode()
        return Fernet(key.encode())

    def _label(self, cat: str | None, sub: str | None = None, hindi=False) -> str:
        if cat == EMERGENCY_CAT:
            return self.lex.emergency_label(sub, hindi) if sub else ('आपात स्थिति' if hindi else 'Emergency')
        c = self.lex.categories.get(cat) if cat else None
        if not c:
            return 'समस्या स्पष्ट नहीं' if hindi else 'Problem not clear'
        s = c.sub(sub) if sub else None
        if s:
            return s.label_hi if hindi else s.label_en
        return c.label_hi if hindi else c.label_en

    def _problem(self, x, tri, hindi=False, unknown=True) -> str | None:
        """Problem name for the read-back and the typing chips. An emergency without a department category is
        named by its type ("Fire"), never "problem not clear"."""
        if x.category:
            return self._label(x.category, x.subcategory, hindi)
        if tri.lane == 'emergency':
            return self.lex.emergency_label(tri.emergency_type, hindi)
        sd = tri.safety or {}           # a danger no department category covers ("deewar gir sakti hai")
        hit = next((h for h in sd.get('hits', []) if h['context'] == 'possible'), None)
        if hit:
            return (hit.get('risk_hi') or hit['label_hi']) if hindi else (hit.get('risk_en') or hit['label_en'])
        haz = next(iter(sd.get('hazards', [])), None)
        if haz:
            return (haz.get('label_hi') or haz['label_en']) if hindi else haz['label_en']
        return self._label(None, None, hindi) if unknown else None

    def _emergency_office(self, p) -> str | None:
        """Office an emergency is filed with: the routed office if any; for emergencies no department covers
        (fire, missing child) the duty officer's desk; otherwise the top suggestion."""
        if p.route.chosen:
            return p.route.chosen.office_id
        if not p.extraction.category and DUTY_OFFICE in self.router.offices:
            return DUTY_OFFICE
        return p.route.top3[0].office_id if p.route.top3 else None

    def _emergency_summary(self, etype: str | None, place: str | None, place_hi: str | None) -> tuple[str, str]:
        en, hi = self.lex.emergency_label(etype), self.lex.emergency_label(etype, hindi=True)
        if place:
            return f'{en} in {place}', f'{place_hi or place}: {hi}'
        return en, hi

    def _link_orphan_emergencies(self) -> None:
        """Emergencies filed before v0.4.2 without a department category never got an issue, so the console
        could only show a banner that would not open. Give each of them its issue once, at start-up."""
        with self.lock, self.Session() as db:
            orphans = db.scalars(select(Item).where(Item.status == 'emergency', Item.issue_id.is_(None))).all()
            for it in orphans:
                if not it.category:
                    etype = (it.triage or {}).get('emergency_type') or 'unknown'
                    it.category, it.subcategory = EMERGENCY_CAT, etype
                    it.summary_en, it.summary_hi = self._emergency_summary(etype, it.place_name, (it.place or {}).get('name_hi'))
                    if (not it.office_id or it.office_id == self.router.fallback) and DUTY_OFFICE in self.router.offices:
                        it.office_id = DUTY_OFFICE
                vec = np.asarray(it.embedding, dtype=np.float32) if it.embedding else self.engine.embedder.embed_one(it.summary_en or it.knn_text)
                office = self._office(it.office_id)
                iss, _action, _sim = attach(db, it, vec, self.s, self.engine.embedder.name,
                                            office['sla_days'] if office else 15, self.s.district_code, at=it.created_at)
                if iss and not iss.office_id:
                    iss.office_id = it.office_id
                audit(db, 'system', 'emergency_linked', 'item', it.id, {'issue': it.issue_id})
            if orphans:
                db.commit()

    def _emergency_contacts(self, iss) -> list[dict]:
        """The helplines the citizens of this issue were told to call (112 first), for the officer to see."""
        nums: list[str] = []
        for m in iss.items:
            if m.status == 'emergency':
                nums += [n for n in (m.triage or {}).get('contacts', []) if n not in nums]
        return [{'number': n, **self.lex.contacts.get(n, {})} for n in nums]

    def _office(self, oid: str | None) -> dict | None:
        if not oid or oid not in self.router.offices:
            return None
        o = self.router.office(oid)
        raw = self.router.offices[oid]
        return {'office_id': oid, 'name_en': o.office_name, 'name_hi': o.office_name_hi, 'short_en': o.office_short,
                'short_hi': raw.get('short_hi') or o.office_name_hi, 'department': o.department,
                'helpline': o.helpline, 'verified': o.verified, 'sla_days': o.sla_days,
                'source': raw.get('source'), 'note': raw.get('note')}

    def track_key(self, ticket: str) -> str:
        """A 6-character code that proves the holder got the ticket's SMS. Derived, not stored: HMAC of the
        ticket under the vault key, so ticket numbers alone (which are sequential) reveal nothing."""
        mac = hmac.new(self._secret, ticket.encode(), hashlib.sha256).digest()
        return base64.b32encode(mac).decode()[:6]

    def _check_key(self, ticket: str, key: str | None) -> None:
        if not key or not hmac.compare_digest(self.track_key(ticket), key.strip().upper()):
            raise Forbidden('tracking code missing or wrong')

    def _track_url(self, ticket: str) -> str:
        return f"{self.s.public_base_url.rstrip('/')}/#/t/{ticket}?k={self.track_key(ticket)}"

    def _get_complaint(self, db, draft_id=None, ticket=None) -> Complaint:
        q = select(Complaint).where(Complaint.draft_id == draft_id) if draft_id else select(Complaint).where(Complaint.ticket_no == ticket)
        c = db.scalar(q)
        if not c:
            raise NotFound('complaint not found')
        return c

    def _msg(self, db, c: Complaint, kind: str, text: str, channel='sms-simulated') -> None:
        db.add(Message(complaint_id=c.id, ticket_no=c.ticket_no, kind=kind, channel=channel, text=text))

    # ================================================================ citizen: preview and places
    def preview(self, text: str, lat: float | None = None, lon: float | None = None) -> dict:
        """What Arzi recognises so far, shown as chips while the citizen types. Keyword rules only: instant,
        free, nothing saved. The full reading happens when the citizen presses continue."""
        text = (text or '').strip()
        if len(text) < 3:
            return {'language': None, 'issues': [], 'emergency': None, 'pii_found': 0, 'source': 'rules'}
        q = self.engine.quick_look(text[:2000], lat, lon)
        issues, em = [], None
        for it in q['issues']:
            x, place, tri = it['extraction'], it['place'], it['triage']
            issues.append({'category': x.category, 'subcategory': x.subcategory,
                           'problem_hi': self._problem(x, tri, True, unknown=False),
                           'problem_en': self._problem(x, tri, unknown=False),
                           'place': ({'name': place.name, 'name_hi': place.name_hi, 'area_type': place.area_type,
                                      'kind': place.kind, 'score': round(place.score, 2)} if place.name else None),
                           'duration_days': x.duration_days, 'vulnerable': x.vulnerable,
                           'vulnerable_hi': [VULNERABLE_HI.get(v, v) for v in x.vulnerable],
                           'lane': tri.lane, 'priority': tri.priority})
            if tri.lane == 'emergency' and em is None:
                em = {'contacts': [{'number': n, **self.lex.contacts.get(n, {})} for n in tri.contacts]}
        return {'language': q['language'], 'issues': issues, 'emergency': em, 'pii_found': q['pii_found'], 'source': 'rules'}

    def places(self) -> list[dict]:
        """The place list for the citizen app's place picker (no coordinates needed there)."""
        gaz = self.engine.gaz
        order = {'sector': 0, 'village': 0, 'locality': 1, 'town': 2, 'block': 3, 'city': 4}
        rows = [{'id': p.id, 'name': gaz.display_name(p), 'name_hi': gaz.display_name(p, hindi=True), 'kind': p.kind,
                 'area_type': p.area_type, 'demo': p.demo} for p in gaz.places.values()]
        # the hand-made places first; villages imported from LGD (hundreds) after them, found by search
        return sorted(rows, key=lambda r: (r['id'].startswith('lgd_'), order.get(r['kind'], 5), r['name']))

    # ================================================================ citizen: drafts and read-back
    def transcribe(self, audio: bytes, filename: str) -> str:
        return self.engine.llm.transcribe(audio, filename)

    def read_image(self, image: bytes, mime: str) -> str:
        return self.engine.llm.read_handwriting(image, mime or 'image/jpeg')

    def _readback(self, pc: ProcessedComplaint) -> dict:
        items, said = [], []
        for p in pc.issues:
            x = p.extraction
            office = p.route.chosen
            if office is None and p.triage.lane == 'emergency':
                oid = self._emergency_office(p)   # same office confirm_draft files an emergency with
                office = self.router.office(oid) if oid else None
            d = x.duration_days
            it = {'problem_hi': self._problem(x, p.triage, True), 'problem_en': self._problem(x, p.triage),
                  'place_hi': p.place.name_hi, 'place_en': p.place.name, 'duration_days': d,
                  'vulnerable': x.vulnerable, 'vulnerable_hi': [VULNERABLE_HI.get(v, v) for v in x.vulnerable],
                  'office_en': office.office_name if office else None, 'office_hi': office.office_name_hi if office else None,
                  'office_note_en': None if office else 'An officer will check it and send it to the right office',
                  'office_note_hi': None if office else 'अधिकारी जाँच करके इसे सही विभाग को भेजेंगे',
                  'lane': p.triage.lane, 'priority': p.triage.priority}
            items.append(it)
            part = f"{it['place_hi'] + ' में ' if it['place_hi'] else ''}{it['problem_hi']}"
            if d and d >= 1:
                part += f', {d:g} दिन से'
            said.append(part)
        offices = [i['office_hi'] for i in items if i['office_hi']]
        speak = 'हमने समझा: ' + '; '.join(said) + '। '
        speak += (f"शिकायत {', '.join(offices)} को भेजी जाएगी। " if offices and len(offices) == len(items)
                  else 'अधिकारी जाँच करके सही विभाग को भेजेंगे। ')
        return {'items': items, 'speak_hi': speak + 'क्या यह सही है?'}

    def _emergency_info(self, pc: ProcessedComplaint) -> dict | None:
        for p in pc.issues:
            if p.triage.lane == 'emergency':
                contacts = [{'number': n, **self.lex.contacts.get(n, {})} for n in p.triage.contacts]
                nums = ' या '.join(p.triage.contacts)
                return {'type': p.triage.emergency_type, 'contacts': contacts, 'needs_confirmation': p.triage.needs_confirmation,
                        'reasons': p.triage.reasons,
                        'message_hi': f'यह आपात स्थिति लगती है। अभी {nums} पर कॉल करें। ड्यूटी अधिकारी को सूचना दी जा रही है।',
                        'message_en': f'This looks like an emergency. Call {" or ".join(p.triage.contacts)} now. The duty officer is being alerted.'}
        return None

    def _question(self, c: Complaint, pc: ProcessedComplaint) -> dict | None:
        """The one question Arzi wants answered before filing, if any: never once filed or in an emergency, at
        most MAX_QUESTIONS per complaint, never the same one twice."""
        answers = c.payload.get('answers') or {}
        if c.ticket_no or pc.lane == 'emergency' or Q.asked_count(answers) >= Q.MAX_QUESTIONS:
            return None
        for p in pc.issues:
            if p.triage.ask and p.triage.ask not in answers:
                if p.triage.ask == 'danger_now':
                    return Q.payload('danger_now', **self._question_why(p, p.triage.safety or {}))
                why = p.triage.ask_why or {}
                q = Q.payload(p.triage.ask, why.get('en'), why.get('hi'), area=p.place.area_type)
                q['effects'] = p.triage.ask_effects
                return q
        return None

    @staticmethod
    def _question_why(p, safety: dict) -> dict:
        if not safety:
            return {}
        hit = next((h for h in safety.get('hits', []) if h['context'] != 'current'), None)
        if hit:
            said = hit.get('marker') or hit['quote']
            return {'why_en': f'You wrote "{said}". Tell us if anyone is in danger right now, and we will treat it as an emergency.',
                    'why_hi': f'आपने लिखा: "{said}"। अगर अभी किसी को ख़तरा है तो बताइए, हम इसे आपात स्थिति मानेंगे।'}
        if safety.get('people'):
            return {'why_en': f'You mention "{safety["people"]}" near a hazard. If anyone is in danger right now, we treat it as an emergency.',
                    'why_hi': f'आपने ख़तरे के पास "{safety["people"]}" का ज़िक्र किया है। अगर अभी किसी को ख़तरा है तो हम इसे आपात स्थिति मानेंगे।'}
        return {}

    def _draft_response(self, c: Complaint) -> dict:
        pc = ProcessedComplaint.model_validate(c.payload)
        followup = next((p.triage.followup for p in pc.issues if p.triage.followup), None)
        redirect = next((p.triage.redirect for p in pc.issues if p.triage.redirect), None)
        return {'draft_id': c.draft_id, 'ticket_no': c.ticket_no, 'status': c.status, 'lane': pc.lane,
                'priority': c.priority, 'language': pc.language, 'extraction_source': pc.extraction_source,
                'text_masked': pc.text_masked, 'pii': pc.pii, 'readback': self._readback(pc),
                'emergency': self._emergency_info(pc), 'followup': followup, 'redirect': redirect,
                'question': self._question(c, pc), 'answers': c.payload.get('answers') or {},
                'asked': c.payload.get('asked') or [],
                'complaint': pc.model_dump(), 'notes': c.notes}

    def _save_vault(self, db, c: Complaint, items: list[dict]) -> None:
        """Seal what an officer may need (a phone number to call back). Everything else masked in the text
        (Aadhaar, PAN, e-mail) is dropped here: it is never written anywhere."""
        for it in items:
            if it['type'] in VAULT_TYPES:
                db.add(VaultEntry(complaint_id=c.id, token=it['token'], type=it['type'],
                                  value_enc=self.fernet.encrypt(it['value'].encode()).decode()))

    def _minimise_vault(self) -> None:
        """Before v0.5 every masked identifier was sealed, Aadhaar and PAN included, though nothing ever read them.
        Delete those once, at start-up, and log it."""
        with self.lock, self.Session() as db:
            rows = db.scalars(select(VaultEntry).where(VaultEntry.type.not_in(VAULT_TYPES))).all()
            if rows:
                kinds = sorted({r.type for r in rows})
                for r in rows:
                    db.delete(r)
                audit(db, 'system', 'vault_minimised', 'vault', '-', {'deleted': len(rows), 'types': kinds})
                db.commit()

    def purge_expired_contacts(self, at: datetime | None = None) -> int:
        """Delete sealed phone numbers once every problem in the complaint has been resolved for
        contact_retention_days. Each deletion is logged. Returns how many complaints lost their number."""
        t = at or now()
        cutoff = t - timedelta(days=self.s.contact_retention_days)
        n = 0
        with self.lock, self.Session() as db:
            ids = [r for (r,) in db.execute(select(VaultEntry.complaint_id).distinct())]
            for cid in ids:
                c = db.get(Complaint, cid)
                if c is None or not c.ticket_no:
                    continue
                closed = []
                for it in c.items:
                    if it.status == 'split':
                        continue
                    if it.issue is not None and it.issue.status == 'resolved' and it.issue.resolved_at:
                        closed.append(it.issue.resolved_at)
                    else:
                        closed = None
                        break
                if not closed or max(closed) > cutoff:
                    continue
                rows = db.scalars(select(VaultEntry).where(VaultEntry.complaint_id == cid)).all()
                for r in rows:
                    db.delete(r)
                audit(db, 'system', 'contact_deleted', 'complaint', c.ticket_no,
                      {'reason': 'retention', 'days_after_resolved': self.s.contact_retention_days,
                       'resolved_at': _iso(max(closed)), 'fields': sorted({r.type for r in rows})})
                n += 1
            if n:
                db.commit()
        self._last_purge = t
        return n

    def create_draft(self, text: str, channel: str = 'web', lat: float | None = None, lon: float | None = None,
                     synthetic: bool = False, at: datetime | None = None) -> dict:
        text = (text or '').strip()
        if not text:
            raise ValueError('empty complaint')
        a = self.engine.analyse(text, channel, lat, lon)
        pc = a.complaint
        with self.lock, self.Session() as db:
            c = Complaint(draft_id=str(uuid.uuid4()), status='draft', lane=pc.lane, priority=Engine.top_priority(pc),
                          channel=channel, language=pc.language, case_type=pc.case_type,
                          extraction_source=pc.extraction_source, text_masked=pc.text_masked, district=self.s.district,
                          payload={**pc.model_dump(), 'knn_texts': a.knn_texts, 'geo': {'lat': lat, 'lon': lon},
                                   'answers': {}},
                          notes=a.notes, synthetic=synthetic, created_at=at or now())
            db.add(c)
            db.flush()
            self._save_vault(db, c, a.mask.items)
            audit(db, 'citizen', 'draft_created', 'complaint', c.draft_id,
                  {'lane': pc.lane, 'extractor': pc.extraction_source, 'pii_masked': len(a.mask.items),
                   'model': self.s.llm_model if pc.extraction_source == 'llm' else 'rules', 'prompt': PROMPT_VERSION,
                   'embedder': self.engine.embedder.name})
            db.commit()
            draft_id = c.draft_id
        if pc.lane == 'emergency':       # never wait for a read-back in an emergency
            self.confirm_draft(draft_id, auto=True, at=at)
        with self.Session() as db:
            return self._draft_response(self._get_complaint(db, draft_id=draft_id))

    def answer_draft(self, draft_id: str, field: str, answer: str) -> dict:
        """The citizen answers the one follow-up question (usually the place). Re-analyse with the answer."""
        answer = (answer or '').strip()
        if not answer:
            raise ValueError('empty answer')
        with self.lock, self.Session() as db:
            c = self._get_complaint(db, draft_id=draft_id)
            if c.ticket_no:
                raise Conflict('already filed')
            m = mask(answer)
            used = {}
            for p in c.payload.get('pii', []):
                used[p['type']] = used.get(p['type'], 0) + 1
            masked_answer, items = m.text, []
            for it in m.items:
                used[it['type']] = used.get(it['type'], 0) + 1
                new_tok = f"[{it['type']}_{used[it['type']]}]"
                masked_answer = masked_answer.replace(it['token'], new_tok, 1)
                items.append({**it, 'token': new_tok})
            label = {'place': 'जगह', 'problem': 'समस्या'}.get(field, 'जानकारी')
            new_text = f'{c.text_masked}\n{label}: {masked_answer}'
            geo, answers = c.payload.get('geo') or {}, c.payload.get('answers') or {}
            a = self.engine.analyse(new_text, c.channel, geo.get('lat'), geo.get('lon'), answers=answers)
            pc = a.complaint
            pc.pii = c.payload.get('pii', []) + [{'token': i['token'], 'type': i['type']} for i in items]
            c.text_masked, c.lane, c.priority, c.case_type = pc.text_masked, pc.lane, Engine.top_priority(pc), pc.case_type
            c.extraction_source, c.language = pc.extraction_source, pc.language
            c.payload = {**pc.model_dump(), 'knn_texts': a.knn_texts, 'geo': geo, 'answers': answers,
                         'asked': c.payload.get('asked') or []}
            c.notes = (c.notes or []) + a.notes + [f'citizen answered: {field}']
            self._save_vault(db, c, items)
            audit(db, 'citizen', 'draft_answered', 'complaint', draft_id, {'field': field, 'lane': pc.lane})
            db.commit()
        if pc.lane == 'emergency':
            self.confirm_draft(draft_id, auto=True)
        with self.Session() as db:
            return self._draft_response(self._get_complaint(db, draft_id=draft_id))

    def answer_question(self, draft_id: str, question_id: str, answer: str) -> dict:
        """The citizen answers one of Arzi's questions with a button (or skips it). The answer becomes a fact and
        the complaint is read again with it; an answer that makes it an emergency files it at once."""
        answer = str(answer or '').strip()
        if not Q.valid_answer(question_id, answer):
            raise ValueError(f'unknown question or answer: {question_id}={answer}')
        with self.lock, self.Session() as db:
            c = self._get_complaint(db, draft_id=draft_id)
            if c.ticket_no:
                raise Conflict('already filed')
            asked_now = self._question(c, ProcessedComplaint.model_validate(c.payload))
            qid, _ = Q.split_key(question_id)
            record = {'id': question_id, 'question': qid, 'answer': answer,
                      'text_hi': Q.bank()[qid]['text_hi'], 'text_en': Q.bank()[qid]['text_en'],
                      'answer_hi': Q.label(qid, answer, True), 'answer_en': Q.label(qid, answer),
                      'why_hi': asked_now['why_hi'] if asked_now and asked_now['id'] == question_id else '',
                      'why_en': asked_now['why_en'] if asked_now and asked_now['id'] == question_id else ''}
            asked = [a for a in (c.payload.get('asked') or []) if a['id'] != question_id] + [record]
            answers = {**(c.payload.get('answers') or {}), question_id: answer}
            geo = c.payload.get('geo') or {}
            a = self.engine.analyse(c.text_masked, c.channel, geo.get('lat'), geo.get('lon'), answers=answers)
            pc = a.complaint
            pc.pii = c.payload.get('pii', [])           # the text was masked when the draft was made
            c.lane, c.priority, c.case_type = pc.lane, Engine.top_priority(pc), pc.case_type
            c.extraction_source, c.language = pc.extraction_source, pc.language
            c.payload = {**pc.model_dump(), 'knn_texts': a.knn_texts, 'geo': geo, 'answers': answers, 'asked': asked}
            c.notes = (c.notes or []) + a.notes + [f'citizen answered {question_id}: {answer}']
            audit(db, 'citizen', 'draft_question_answered', 'complaint', draft_id,
                  {'question': question_id, 'answer': answer, 'lane': pc.lane, 'priority': c.priority})
            db.commit()
        if pc.lane == 'emergency':
            self.confirm_draft(draft_id, auto=True)
        with self.Session() as db:
            return self._draft_response(self._get_complaint(db, draft_id=draft_id))

    def _next_ticket(self, db, t: datetime) -> str:
        prefix = f'ARZ-{self.s.district_code}-{t.strftime("%y")}-'
        last = db.scalar(select(func.max(Complaint.ticket_no)).where(Complaint.ticket_no.like(prefix + '%')))
        n = int(last.rsplit('-', 1)[1]) + 1 if last else 1
        return f'{prefix}{n:04d}'

    def _save_contact(self, db, c: Complaint, phone: str) -> None:
        """The citizen's mobile number for updates, typed in its own box: sealed in the vault, never in the text."""
        m = MOBILE.match(re.sub(r'[\s\-()]', '', phone or ''))
        if not m:
            raise ValueError('mobile number must be 10 digits starting with 6, 7, 8 or 9')
        if db.scalar(select(VaultEntry).where(VaultEntry.complaint_id == c.id, VaultEntry.token == '[CONTACT]')):
            return
        d = m.group(1)
        db.add(VaultEntry(complaint_id=c.id, token='[CONTACT]', type='PHONE',
                          value_enc=self.fernet.encrypt(f'{d[:5]} {d[5:]}'.encode()).decode()))
        audit(db, 'citizen', 'contact_added', 'complaint', c.ticket_no or c.draft_id, {'fields': ['PHONE']})

    def confirm_draft(self, draft_id: str, insist: bool = False, auto: bool = False, at: datetime | None = None,
                      phone: str | None = None) -> dict:
        """File the complaint: ticket number, one item per problem, clustering, messages, audit.
        Calling it again on a filed complaint only adds a missing phone number (an emergency is filed before
        the citizen can type one) and returns the same acknowledgement."""
        with self.lock, self.Session() as db:
            c = self._get_complaint(db, draft_id=draft_id)
            if phone and phone.strip():
                self._save_contact(db, c, phone)
            if c.ticket_no:
                db.commit()
                return self._ack(db, c)
            pc = ProcessedComplaint.model_validate(c.payload)
            if pc.lane == 'redirect' and not insist:
                raise Conflict('This request belongs to another channel. Confirm with insist=true to file it anyway.')
            knn_texts = c.payload.get('knn_texts') or [pc.text_masked] * len(pc.issues)
            t = at or now()
            c.ticket_no, c.filed_at = self._next_ticket(db, t), t
            emb = self.engine.embedder
            for idx, p in enumerate(pc.issues):
                lane, route = p.triage.lane, p.route
                office_id = route.chosen.office_id if route.chosen else None
                x = p.extraction
                category, subcategory, summary_en, summary_hi = x.category, x.subcategory, x.summary_en, x.summary_hi
                if lane == 'emergency':
                    status = 'emergency'
                    office_id = office_id or self._emergency_office(p)
                    if not category:   # fire, missing child...: still an issue, so the officer can open it
                        category, subcategory = EMERGENCY_CAT, p.triage.emergency_type or 'unknown'
                        summary_en, summary_hi = self._emergency_summary(subcategory, p.place.name, p.place.name_hi)
                elif lane == 'route' and office_id:
                    status = 'routed'
                else:
                    status = 'needs_review'
                it = Item(complaint_id=c.id, idx=idx, status=status, lane=lane, priority=p.triage.priority,
                          category=category, subcategory=subcategory, place_name=p.place.name,
                          area_type=p.place.area_type, lat=p.place.lat, lon=p.place.lon, office_id=office_id,
                          summary_en=summary_en, summary_hi=summary_hi, knn_text=knn_texts[idx],
                          extraction=x.model_dump(), place=p.place.model_dump(), triage=p.triage.model_dump(),
                          route=route.model_dump(), created_at=t)
                db.add(it)
                db.flush()
                vec = emb.embed_one(it.summary_en or it.knn_text)
                it.embedding = [round(float(v), 5) for v in vec]
                if status in ('routed', 'emergency'):
                    office = self._office(office_id)
                    iss, action, sim = attach(db, it, vec, self.s, emb.name, office['sla_days'] if office else 15,
                                              self.s.district_code, at=t)
                    if iss and not iss.office_id:
                        iss.office_id = office_id
                    if iss:      # related problems in other departments: a suggestion for an officer, never a merge
                        INC.suggest_for(db, iss, self.s, self.router.offices,
                                        personal=bool((it.extraction or {}).get('personal_case')))
                    p.issue_id, p.cluster_action, p.similarity = it.issue_id, action, sim
                else:
                    best, sim = find_best(db, it, vec, self.s, emb.name)
                    if best is not None and sim >= self.s.cluster_thresholds.get(emb.name, (0.8, 0.7))[1]:
                        it.suggested_issue_id, it.similarity = best.id, round(sim, 3)
                audit(db, 'system', 'item_filed', 'item', it.id,
                      {'ticket': c.ticket_no, 'status': status, 'office': office_id, 'issue': it.issue_id,
                       'confidence': route.confidence, 'auto': route.auto})
                if status == 'emergency':
                    audit(db, 'system', 'duty_officer_alerted', 'item', it.id,
                          {'type': p.triage.emergency_type, 'contacts': p.triage.contacts})
                    self._msg(db, c, 'duty_alert', f'Emergency {c.ticket_no}: {summary_en}. Confirm and act.',
                              channel='duty-desk-simulated')
            statuses = {i.status for i in c.items}
            c.status = 'emergency' if 'emergency' in statuses else ('needs_review' if statuses == {'needs_review'} else 'filed')
            pc.ticket_no = c.ticket_no
            c.payload = {**pc.model_dump(), 'knn_texts': knn_texts, 'geo': c.payload.get('geo') or {},
                         'answers': c.payload.get('answers') or {}, 'asked': c.payload.get('asked') or []}
            db.flush()
            self._msg(db, c, 'ack', self._ack_text(db, c))
            audit(db, 'citizen' if not auto else 'system', 'complaint_filed', 'complaint', c.ticket_no,
                  {'items': len(pc.issues), 'insist': insist})
            db.commit()
            return self._ack(db, c)

    def _ack_text(self, db, c: Complaint) -> str:
        url = self._track_url(c.ticket_no)
        if c.status == 'emergency':
            em = next((i for i in c.items if i.status == 'emergency'), None)
            nums = ' या '.join((em.triage or {}).get('contacts', ['112'])) if em else '112'
            return f'Arzi: आपात शिकायत {c.ticket_no} दर्ज। अभी {nums} पर कॉल करें। ड्यूटी अधिकारी को सूचना दे दी गई है।'
        parts = [f'Arzi: आपकी शिकायत {c.ticket_no} दर्ज हो गई।']
        for it in c.items:
            o = self._office(it.office_id) if it.status == 'routed' else None
            parts.append(f"विभाग: {o['name_hi']}।" if o else 'अधिकारी जाँच करके सही विभाग को भेजेंगे।')
            if it.issue and it.issue.member_count > 1:
                parts.append(f'आपके इलाके से {it.issue.member_count - 1} और लोगों ने यही समस्या बताई है।')
        parts.append(f'स्थिति देखें: {url}')
        return ' '.join(parts)

    def _ack(self, db, c: Complaint) -> dict:
        items = []
        for it in c.items:
            o = self._office(it.office_id)
            items.append({'item_id': it.id, 'idx': it.idx, 'status': it.status, 'priority': it.priority,
                          'problem_en': self._label(it.category, it.subcategory),
                          'problem_hi': self._label(it.category, it.subcategory, True), 'place': it.place_name,
                          'office': o, 'issue_id': it.issue_id,
                          'others_reported': (it.issue.member_count - 1) if it.issue else 0,
                          'relief': self._relief(db, it, now())})
        msg = db.scalar(select(Message).where(Message.complaint_id == c.id, Message.kind == 'ack').order_by(Message.id.desc()))
        has_phone = db.scalar(select(func.count(VaultEntry.id)).where(VaultEntry.complaint_id == c.id,
                                                                     VaultEntry.type == 'PHONE')) or 0
        return {'ticket_no': c.ticket_no, 'track_key': self.track_key(c.ticket_no), 'status': c.status, 'items': items,
                'track_url': self._track_url(c.ticket_no), 'message_hi': msg.text if msg else None,
                'has_phone': bool(has_phone)}

    # ================================================================ citizen: tracking
    def track(self, ticket: str, key: str | None = None) -> dict:
        self._check_key(ticket, key)
        with self.Session() as db:
            c = self._get_complaint(db, ticket=ticket)
            events = [{'at': _iso(c.filed_at), 'en': 'Complaint filed', 'hi': 'शिकायत दर्ज हुई', 'kind': 'filed'}]
            items = []
            for it in c.items:
                o = self._office(it.office_id)
                if it.status == 'emergency':
                    events.append({'at': _iso(c.filed_at), 'en': 'Emergency: duty officer alerted', 'hi': 'आपात स्थिति: ड्यूटी अधिकारी को सूचना', 'kind': 'emergency'})
                if o and it.status in ('routed', 'emergency', 'resolved'):
                    events.append({'at': _iso(c.filed_at), 'en': f"Sent to {o['name_en']}", 'hi': f"{o['name_hi']} को भेजी गई", 'kind': 'routed'})
                if it.status == 'needs_review':
                    events.append({'at': _iso(c.filed_at), 'en': 'An officer is choosing the right office', 'hi': 'अधिकारी सही विभाग चुन रहे हैं', 'kind': 'review'})
                if it.issue:
                    iss = it.issue
                    events.append({'at': _iso(iss.last_seen), 'en': f'{iss.member_count} complaints linked as one issue ({iss.id})',
                                   'hi': f'{iss.member_count} शिकायतें एक मुद्दे में जुड़ीं ({iss.id})', 'kind': 'linked'})
                    for u in db.scalars(select(IssueUpdate).where(IssueUpdate.issue_id == iss.id).order_by(IssueUpdate.id)):
                        if u.officer == 'citizen feedback':
                            events.append({'at': _iso(u.created_at), 'kind': 'reopened',
                                           'en': 'A citizen said it is not fixed, so the issue is open again',
                                           'hi': 'एक नागरिक ने बताया कि समस्या ठीक नहीं हुई, इसलिए मुद्दा फिर से खुला'})
                        else:
                            events.append({'at': _iso(u.created_at), 'en': u.text, 'hi': u.text, 'kind': u.status_after})
                items.append({'idx': it.idx, 'status': it.status, 'problem_en': self._label(it.category, it.subcategory),
                              'problem_hi': self._label(it.category, it.subcategory, True), 'place': it.place_name,
                              'office': o, 'issue_id': it.issue_id, 'relief': self._relief(db, it, now())})
            msgs = [{'at': _iso(m.created_at), 'kind': m.kind, 'channel': m.channel, 'text': m.text}
                    for m in db.scalars(select(Message).where(Message.complaint_id == c.id, Message.channel == 'sms-simulated').order_by(Message.id))]
            events.sort(key=lambda e: e['at'] or '')
            fb = db.scalar(select(Feedback).where(Feedback.complaint_id == c.id).order_by(Feedback.id.desc()))
            resolved_now = any(it.status == 'resolved' or (it.issue is not None and it.issue.status == 'resolved')
                               for it in c.items)
            return {'ticket_no': c.ticket_no, 'status': c.status, 'text_masked': c.text_masked, 'items': items,
                    'events': events, 'messages': msgs, 'resolved': resolved_now,
                    'feedback': {'resolved': fb.resolved, 'at': _iso(fb.created_at)} if fb else None}

    def feedback(self, ticket: str, key: str | None, resolved: bool, comment: str | None = None) -> dict:
        """The citizen answers "was it fixed?". A "no" reopens every resolved issue the complaint belongs to."""
        self._check_key(ticket, key)
        with self.lock, self.Session() as db:
            c = self._get_complaint(db, ticket=ticket)
            done = sorted({it.issue for it in c.items if it.issue is not None and it.issue.status == 'resolved'},
                          key=lambda i: i.id)
            if not done:
                raise Conflict('this complaint is not marked resolved yet')
            text = mask(comment).text if comment and comment.strip() else None
            reopened = []
            for iss in done:
                db.add(Feedback(complaint_id=c.id, ticket_no=c.ticket_no, issue_id=iss.id, resolved=resolved,
                                comment_masked=text))
                if not resolved:
                    iss.status, iss.resolved_at = 'open', None
                    for m in iss.items:
                        if m.status == 'resolved':
                            m.status = 'routed'
                    db.add(IssueUpdate(issue_id=iss.id, officer='citizen feedback', status_after='open',
                                       text='A citizen says the problem is not fixed. The issue is open again.'))
                    reopened.append(iss.id)
            audit(db, 'citizen', 'citizen_feedback', 'complaint', c.ticket_no,
                  {'resolved': resolved, 'reopened': reopened, 'comment': bool(text)})
            db.commit()
            return {'ticket_no': c.ticket_no, 'resolved': resolved, 'reopened': reopened}

    # ================================================================ officers: queue, issues, map
    # ================================================================ v0.6: time to fix and quick relief
    def _eta(self, db, office_id: str | None, category: str | None, subcategory: str | None, t: datetime,
             memo: dict | None = None) -> dict | None:
        """How long similar issues took (see insights.py): Kaplan-Meier over the last ETA_WINDOW_DAYS at the same
        office, for the same problem, else the same kind of problem, else the whole office, until at least
        ETA_MIN_RESOLVED were resolved. Issues still open count as not fixed yet."""
        o = self._office(office_id)
        if not o:
            return None
        out = {'time_limit_days': o.get('sla_days'), 'window_days': ETA_WINDOW_DAYS, 'basis': None, 'cases': 0,
               'resolved': 0, 'low_hours': None, 'typical_hours': None, 'high_hours': None, 'synthetic': False}
        levels = ([('same problem', (Issue.category == category, Issue.subcategory == subcategory))] if subcategory else []) + \
                 ([('same kind of problem', (Issue.category == category,))] if category else []) + [('same office', ())]
        since = t - timedelta(days=ETA_WINDOW_DAYS)
        for basis, conds in levels:
            key = (office_id, basis, category, subcategory)
            if memo is None or key not in memo:
                rows = db.execute(select(Issue.created_at, Issue.resolved_at, Issue.status, func.max(Complaint.synthetic))
                                  .join(Item, Item.issue_id == Issue.id).join(Complaint, Complaint.id == Item.complaint_id)
                                  .where(Issue.office_id == office_id, Issue.created_at >= since, Issue.status != 'merged',
                                         *conds).group_by(Issue.id)).all()
                cases = [(((r[1] if r[2] == 'resolved' and r[1] else t) - r[0]).total_seconds() / 3600,
                          r[2] == 'resolved' and r[1] is not None) for r in rows]
                result = (km_quantiles(cases), any(bool(r[3]) for r in rows))
                if memo is None:
                    memo = {}
                memo[key] = result
            km, synthetic = memo[key]
            if km and km['resolved'] >= ETA_MIN_RESOLVED and km['q50'] is not None:
                r1 = (lambda h: round(h, 1) if h is not None else None)  # noqa: E731
                return {**out, 'basis': basis, 'cases': km['cases'], 'resolved': km['resolved'], 'synthetic': synthetic,
                        'low_hours': r1(km['q25']), 'typical_hours': r1(km['q50']), 'high_hours': r1(km['q75'])}
        return out

    def _relief(self, db, it: Item, t: datetime) -> dict | None:
        """What can help a citizen while they wait, only from what is already theirs or public: the latest officer
        update on the issue their complaint joined; the same problem fixed nearby in the last NEARBY_DAYS (problems
        of an area only, with the officer's closing note masked again; never another citizen's complaint); the
        office's helpline; and how long similar issues took. Shown beside filing, never instead of it."""
        if it.status == 'emergency' or not it.category:
            return None
        from .places import haversine_km
        iss, o = it.issue, self._office(it.office_id)
        out = {'latest_update': None, 'fixed_nearby': [], 'helpline': None, 'eta': None}
        if iss is not None:
            u = db.scalar(select(IssueUpdate).where(IssueUpdate.issue_id == iss.id, IssueUpdate.officer != 'citizen feedback')
                          .order_by(IssueUpdate.id.desc()))
            if u:
                out['latest_update'] = {'text': mask(u.text).text, 'at': _iso(u.created_at), 'status': u.status_after}
        if not (it.extraction or {}).get('personal_case') and it.lat is not None:
            radius = 3.0 if it.area_type == 'urban' else 10.0
            near = []
            for r in db.scalars(select(Issue).where(Issue.status == 'resolved', Issue.category == it.category,
                                                    Issue.resolved_at >= t - timedelta(days=NEARBY_DAYS),
                                                    Issue.lat.is_not(None))):
                if (iss is not None and r.id == iss.id) or any((m.extraction or {}).get('personal_case') for m in r.items):
                    continue
                km = haversine_km(it.lat, it.lon, r.lat, r.lon)
                if km > radius:
                    continue
                note = db.scalar(select(IssueUpdate).where(IssueUpdate.issue_id == r.id, IssueUpdate.status_after == 'resolved')
                                 .order_by(IssueUpdate.id.desc()))
                near.append(((r.subcategory != it.subcategory), round(km, 1), -r.resolved_at.timestamp(), {
                    'label': self._label(r.category, r.subcategory), 'label_hi': self._label(r.category, r.subcategory, True),
                    'place_name': r.place_name,
                    'place_hi': next(((m.place or {}).get('name_hi') for m in r.items if (m.place or {}).get('name_hi')), None),
                    'km': round(km, 1), 'resolved_at': _iso(r.resolved_at),
                    'hours_to_fix': round((r.resolved_at - r.created_at).total_seconds() / 3600, 1),
                    'note': mask(note.text).text if note else None}))
            out['fixed_nearby'] = [x[3] for x in sorted(near, key=lambda x: x[:3])[:3]]
        if o and o.get('helpline'):
            out['helpline'] = {'number': o['helpline'], 'office_en': o['short_en'], 'office_hi': o.get('short_hi'),
                               'source': o.get('source')}
        if o:
            out['eta'] = self._eta(db, it.office_id, it.category, it.subcategory, t)
        return out

    def seed_history(self, t: datetime) -> int:
        """(v0.6) Synthetic issues resolved over the last 90 days (data/demo_history.json), so the time-to-fix
        estimates and "fixed nearby" have something to show in the demo. Each is filed through the real pipeline and
        resolved by a demo officer with a closing note, both backdated. Run before the open demo complaints, so
        nothing open can join them."""
        with self.Session() as db:
            if db.scalar(select(func.count(Issue.id))):
                # history filed into a database with issues could join open ones and then close them: only into an
                # empty database (make reset, then make seed)
                logging.getLogger('arzi.service').info('demo history skipped: the database already has issues')
                return 0
        rows = [r for r in json.loads((DATA_DIR / 'demo_history.json').read_text(encoding='utf-8')) if 'text' in r]
        done = 0
        for r in sorted(rows, key=lambda r: -r['days_ago']):
            at = t - timedelta(days=r['days_ago'])
            d = self.create_draft(r['text'], channel='web', synthetic=True, at=at)
            if d.get('ticket_no'):
                continue
            try:
                ack = self.confirm_draft(d['draft_id'], at=at)
            except Conflict:
                continue
            ids = sorted({i['issue_id'] for i in ack.get('items', []) if i.get('issue_id')})
            fixed = at + timedelta(hours=r['fixed_after_hours'])
            for iid in ids:
                self.post_update(iid, 'Demo officer (synthetic history)', r['note'], 'resolved')
            with self.lock, self.Session() as db:
                for iid in ids:
                    iss = db.get(Issue, iid)
                    iss.resolved_at = fixed
                    for u in db.scalars(select(IssueUpdate).where(IssueUpdate.issue_id == iid)):
                        u.created_at = fixed
                    for m in iss.items:
                        for msg in db.scalars(select(Message).where(Message.complaint_id == m.complaint_id,
                                                                    Message.kind == 'resolved')):
                            msg.created_at = fixed
                db.commit()
            done += bool(ids)
        return done

    # ================================================================ officer accounts (v0.5)
    def _accounts_setup(self) -> None:
        from .accounts import DEMO, DEMO_PASSWORD, Sessions, hash_password
        secret = (self.s.session_secret or '').encode()
        if not secret:
            p = self.s.cache_dir / 'session.key'           # development default, like the vault key
            p.parent.mkdir(parents=True, exist_ok=True)
            if not p.exists():
                p.write_bytes(secrets.token_bytes(32))
            secret = p.read_bytes()
        self.sessions = Sessions(secret, self.s.session_hours)
        if self.s.auth_mode != 'accounts':
            return                                          # open mode (development): no logins, no accounts needed
        with self.Session() as db:
            if self.s.demo_accounts and not db.scalar(select(func.count(Officer.username))):
                for username, name, role, office in DEMO:
                    db.add(Officer(username=username, name=name, role=role, office_id=office, demo=True,
                                   password_hash=hash_password(DEMO_PASSWORD)))
                db.commit()

    @staticmethod
    def _account_dict(o: Officer) -> dict:
        return {'username': o.username, 'name': o.name, 'role': o.role, 'office_id': o.office_id, 'demo': o.demo}

    def login(self, username: str, password: str) -> dict:
        from .accounts import check_password, check_unknown_user
        with self.lock, self.Session() as db:
            o = db.get(Officer, (username or '').strip().lower())
            ok = check_password(password or '', o.password_hash) if o else check_unknown_user(password or '')
            if not o or not o.active or not ok:
                audit(db, (username or '?')[:32], 'login_failed', 'officer', (username or '?')[:32], {})
                db.commit()
                raise Forbidden('wrong username or password')
            token, exp = self.sessions.issue(o.username)
            audit(db, o.name, 'login', 'officer', o.username, {'role': o.role, 'office': o.office_id})
            db.commit()
            return {'token': token, 'expires': exp, **self._account_dict(o), 'office': self._office(o.office_id)}

    def account(self, token: str | None) -> dict | None:
        """The officer a session token belongs to, or None if it is forged, expired, ended by a logout or the account
        is off."""
        data = self.sessions.verify(token)
        if not data:
            return None
        with self.Session() as db:
            o = db.get(Officer, data['u'])
            if not o or not o.active or (o.sessions_from and data.get('iat', 0) <= o.sessions_from):
                return None
            return {**self._account_dict(o), 'office': self._office(o.office_id)}

    def logout(self, username: str) -> None:
        """End every session of this officer (tokens are signed, not stored, so they end by time)."""
        import time
        with self.lock, self.Session() as db:
            o = db.get(Officer, username)
            if o:
                o.sessions_from = time.time()
                audit(db, o.name, 'logout', 'officer', o.username, {})
                db.commit()

    def set_password(self, username: str, password: str) -> dict:
        import time
        from .accounts import hash_password
        if len(password) < 10:
            raise ValueError('password at least 10 characters')
        with self.lock, self.Session() as db:
            o = db.get(Officer, username.strip().lower())
            if not o:
                raise NotFound('no such account')
            o.password_hash, o.demo, o.sessions_from = hash_password(password), False, time.time()
            audit(db, 'admin', 'password_changed', 'officer', o.username, {})
            db.commit()
            return self._account_dict(o)

    def disable_account(self, username: str) -> dict:
        with self.lock, self.Session() as db:
            o = db.get(Officer, username.strip().lower())
            if not o:
                raise NotFound('no such account')
            o.active = False
            audit(db, 'admin', 'account_disabled', 'officer', o.username, {})
            db.commit()
            return {**self._account_dict(o), 'active': False}

    def _auth_info(self) -> dict:
        info = {'mode': self.s.auth_mode, 'session_hours': self.s.session_hours, 'demo_accounts': []}
        if self.s.auth_mode == 'accounts':
            with self.Session() as db:
                info['demo_accounts'] = [{**self._account_dict(o), 'office': (self._office(o.office_id) or {}).get('short_en')}
                                         for o in db.scalars(select(Officer).where(Officer.demo, Officer.active)
                                                             .order_by(Officer.created_at, Officer.username))]
        return info

    def add_account(self, username: str, name: str, role: str, office_id: str | None, password: str) -> dict:
        from .accounts import ROLES, hash_password
        username = username.strip().lower()
        if role not in ROLES or (role == 'desk' and office_id not in self.router.offices) or len(password) < 10:
            raise ValueError('role must be district, desk or admin; a desk needs a known office; password at least 10 characters')
        with self.lock, self.Session() as db:
            if db.get(Officer, username):
                raise Conflict('that username exists')
            o = Officer(username=username, name=name, role=role, office_id=office_id if role == 'desk' else None,
                        password_hash=hash_password(password))
            db.add(o)
            audit(db, 'admin', 'account_added', 'officer', username, {'role': role, 'office': office_id})
            db.commit()
            return self._account_dict(o)

    def list_accounts(self) -> list[dict]:
        with self.Session() as db:
            return [self._account_dict(o) for o in db.scalars(select(Officer).order_by(Officer.username))]

    # ================================================================ desks (v0.5): one office's view of the console
    # A desk is the office an officer works at. It filters what the officer sees and limits what they can change:
    # a desk updates only its own issues, decides only connected problems that involve it, and leaves routing of
    # unassigned complaints to the district grievance cell (no desk). It is a view chosen in the console, not a
    # login: officers share one token and are not authenticated (see README, honest limits).
    def _check_desk(self, desk: str | None, office_id: str | None, what: str = 'this issue') -> None:
        if desk and office_id != desk:
            owner = (self._office(office_id) or {}).get('short_en') or 'no office yet'
            raise Forbidden(f'{what} belongs to {owner}, not to your desk; only that desk or the district grievance '
                            'cell can change it')

    def _incident_dict(self, db, inc: Incident, with_issues: bool = True) -> dict:
        rule = INC.rule_of(inc)
        out = {'id': inc.id, 'kind': inc.kind, 'link_id': inc.link_id, 'label_en': rule.get('label_en', inc.link_id),
               'label_hi': rule.get('label_hi', ''), 'why_en': rule.get('why_en', ''), 'why_hi': rule.get('why_hi', ''),
               'status': inc.status, 'place_name': inc.place_name, 'evidence': inc.evidence,
               'created_at': _iso(inc.created_at), 'updated_at': _iso(inc.updated_at), 'decided_by': inc.decided_by,
               'decided_at': _iso(inc.decided_at), 'reason': inc.reason,
               'basis': 'A suggestion from links the team wrote down (data/incident_links.yaml), not a finding'}
        if with_issues:
            out['issues'] = []
            for iid in inc.issue_ids:
                i = db.get(Issue, iid)
                if i:
                    o = self._office(i.office_id)
                    out['issues'].append({'id': i.id, 'label': self._label(i.category, i.subcategory),
                                          'place_name': i.place_name, 'office_id': i.office_id,
                                          'office': o['short_en'] if o else None,
                                          'office_name': o['name_en'] if o else None, 'priority': i.priority,
                                          'status': i.status, 'member_count': i.member_count,
                                          'created_at': _iso(i.created_at)})
        return out

    def _incidents_by_issue(self, db) -> dict:
        out: dict = {}
        for inc in db.scalars(select(Incident).where(Incident.status != 'rejected').order_by(Incident.seq)):
            for iid in inc.issue_ids:
                out.setdefault(iid, inc)
        return out

    def incidents(self, status: str = 'open', desk: str | None = None) -> dict:
        """Incident suggestions for officers. 'open' = suggested or confirmed. A desk sees those that involve it."""
        with self.Session() as db:
            q = select(Incident).order_by(Incident.seq.desc())
            if status == 'open':
                q = q.where(Incident.status.in_(('suggested', 'confirmed')))
            elif status != 'all':
                q = q.where(Incident.status == status)
            rows = [self._incident_dict(db, i) for i in db.scalars(q)]
            if desk:
                rows = [r for r in rows if any(x['office_id'] == desk for x in r['issues'])]
                mine = [self._incident_dict(db, i) for i in db.scalars(select(Incident))]
                counts: dict = {}
                for r in mine:
                    if any(x['office_id'] == desk for x in r['issues']):
                        counts[r['status']] = counts.get(r['status'], 0) + 1
            else:
                counts = {s: n for s, n in db.execute(select(Incident.status, func.count(Incident.id)).group_by(Incident.status))}
            return {'incidents': rows, 'counts': counts,
                    'note': 'Suggestions only: an officer confirms or rejects; issues are never merged and no cause is claimed.'}

    def decide_incident(self, incident_id: str, officer: str, action: str, reason: str = '',
                        desk: str | None = None) -> dict:
        reason = (reason or '').strip()
        if action not in ('confirm', 'reject'):
            raise ValueError('action must be confirm or reject')
        if action == 'reject' and len(reason) < 5:
            raise ValueError('say briefly why they are not related (at least 5 characters)')
        with self.lock, self.Session() as db:
            inc = db.get(Incident, incident_id)
            if not inc:
                raise NotFound('incident not found')
            if desk and desk not in {(db.get(Issue, i) or Issue()).office_id for i in inc.issue_ids}:
                raise Forbidden('this connected problem does not involve your desk; one of its offices or the '
                                'district grievance cell decides it')
            if inc.status != 'suggested':
                raise Conflict(f'this suggestion is already {inc.status}')
            inc.status = 'confirmed' if action == 'confirm' else 'rejected'
            inc.decided_by, inc.decided_at, inc.reason, inc.updated_at = officer, now(), reason or None, now()
            audit(db, officer, f'incident_{inc.status}', 'incident', inc.id, {'issues': inc.issue_ids, 'reason': reason})
            db.commit()
            return self._incident_dict(db, inc)

    def _issue_row(self, iss: Issue, t: datetime, incident: Incident | None = None) -> dict:
        o = self._office(iss.office_id)
        confs = [(m.route or {}).get('confidence', 0) for m in iss.items]
        top = max(iss.items, key=lambda m: ORDER.index(m.priority), default=None)
        sla_left = (iss.sla_due - t).total_seconds() / 3600 if iss.sla_due else None
        # (v0.6) ageing: past its time limit an issue goes up a level (two past twice the limit), never above P1
        aged, raised, hours_over = aged_priority(iss.priority, iss.sla_due, (o or {}).get('sla_days'), t,
                                                 iss.status in ACTIVE_ISSUE)
        return {'id': iss.id, 'category': iss.category, 'category_label': self._label(iss.category),
                'subcategory': iss.subcategory, 'label': self._label(iss.category, iss.subcategory),
                'label_hi': self._label(iss.category, iss.subcategory, True), 'place_name': iss.place_name,
                'area_type': iss.area_type, 'lat': iss.lat, 'lon': iss.lon, 'priority': aged,
                'priority_before_age': iss.priority, 'raised_by_age': raised,
                'age_reason': age_reason(iss.priority, aged, hours_over, (o or {}).get('sla_days')) if raised else None,
                'status': iss.status, 'member_count': iss.member_count, 'vulnerable_count': iss.vulnerable_count,
                'office': o, 'created_at': _iso(iss.created_at), 'last_seen': _iso(iss.last_seen),
                'age_hours': round((t - iss.created_at).total_seconds() / 3600, 1),
                'sla_due': _iso(iss.sla_due), 'sla_hours_left': round(sla_left, 1) if sla_left is not None else None,
                'route_confidence': round(sum(confs) / len(confs), 2) if confs else None,
                'why': (top.triage or {}).get('reasons', []) if top else [],
                'summary_en': iss.summary_en, 'summary_hi': iss.summary_hi,
                'rule': (top.route or {}).get('rule') if top else None,
                'checks': (top.route or {}).get('checks') or [] if top else [],
                'own_priority': own_priority(iss),
                'personal_case': any((m.extraction or {}).get('personal_case') for m in iss.items),
                'raised_by_reports': iss.priority != own_priority(iss),
                'emergency': any(m.status == 'emergency' for m in iss.items),
                'emergency_cleared': next(((m.triage or {}).get('emergency_cleared') for m in iss.items
                                           if (m.triage or {}).get('emergency_cleared')), None),
                'emergency_contacts': self._emergency_contacts(iss),
                'reopened': iss.status != 'resolved' and bool(self._feedback_counts(iss)['not_fixed']),
                'incident': ({'id': incident.id, 'status': incident.status, 'label_en': INC.rule_of(incident).get('label_en')}
                             if incident else None)}

    @staticmethod
    def _feedback_counts(iss: Issue) -> dict:
        from sqlalchemy.orm import object_session
        db = object_session(iss)
        rows = db.execute(select(Feedback.resolved, func.count(Feedback.id)).where(Feedback.issue_id == iss.id)
                          .group_by(Feedback.resolved)).all() if db else []
        counts = {bool(r): n for r, n in rows}
        return {'fixed': counts.get(True, 0), 'not_fixed': counts.get(False, 0)}

    def queue(self, limit: int = 100, desk: str | None = None) -> dict:
        t = now()
        if self._last_purge is None or (t - self._last_purge) > timedelta(minutes=10):
            self.purge_expired_contacts(t)
        with self.Session() as db:
            q = select(Issue).where(Issue.status.in_(ACTIVE_ISSUE))
            if desk:
                q = q.where(Issue.office_id == desk)
            issues = db.scalars(q).all()
            # fairness: a problem raised one level only because many people reported it never goes ahead of one
            # that is as urgent on its own (a single report from a village with few phones is not buried)
            sla = {oid: (self._office(oid) or {}).get('sla_days') for oid in {i.office_id for i in issues}}
            aged = {i.id: aged_priority(i.priority, i.sla_due, sla.get(i.office_id), t)[0] for i in issues}
            issues.sort(key=lambda i: (-ORDER.index(aged[i.id]), -ORDER.index(own_priority(i)), -i.member_count,
                                       -i.vulnerable_count, i.created_at))
            unplaced = [] if desk else db.scalars(select(Item).where(Item.status == 'emergency',
                                                                      Item.issue_id.is_(None))).all()
            inc = self._incidents_by_issue(db)
            mine = {v.id: v for k, v in inc.items() if not desk or k in {i.id for i in issues}}
            return {'issues': [self._issue_row(i, t, inc.get(i.id)) for i in issues[:limit]],
                    'desk': self._office(desk) if desk else None,
                    'alerts_count': len(self._alert_list(db, desk, t)),
                    'incidents_suggested': sum(1 for x in mine.values() if x.status == 'suggested'),
                    'emergencies_without_place': [{'item_id': i.id, 'ticket_no': i.complaint.ticket_no,
                                                   'summary_en': i.summary_en, 'priority': i.priority} for i in unplaced],
                    'stats': self._stats(db, t, desk),
                    'order_rule': ('Safety first. Then urgency of the problem itself: an issue raised one level because '
                                   f'{BIG_ISSUE} or more people reported it never goes ahead of one as urgent on its own. '
                                   'Then people affected, vulnerable people and time open. An issue past its time limit '
                                   'goes up one level, two past twice the limit, never above P1.')}

    def _stats(self, db, t: datetime, desk: str | None = None) -> dict:
        day = t - timedelta(hours=24)
        today = db.scalar(select(func.count(Complaint.id)).where(Complaint.filed_at >= day)) or 0
        mine = (lambda q: q.where(Issue.office_id == desk)) if desk else (lambda q: q)  # noqa: E731
        open_issues = db.scalar(mine(select(func.count(Issue.id)).where(Issue.status.in_(ACTIVE_ISSUE)))) or 0
        clustered = db.scalar(select(func.count(Item.id)).where(Item.issue_id.is_not(None))) or 0
        joined = sum(max(0, i.member_count - 1) for i in db.scalars(select(Issue).where(Issue.status != 'merged')))
        review = db.scalar(select(func.count(Item.id)).where(Item.status == 'needs_review')) or 0
        near = 0
        for iss in db.scalars(mine(select(Issue).where(Issue.status.in_(ACTIVE_ISSUE)))):
            if iss.sla_due and (iss.sla_due - t) < timedelta(days=2):
                near += 1
        filed_items = db.scalar(select(func.count(Item.id))) or 0
        auto = db.scalar(select(func.count(Item.id)).where(Item.status.in_(('routed', 'resolved')))) or 0
        return {'complaints_24h': today, 'open_issues': open_issues,
                'joined_existing_share': round(joined / clustered, 2) if clustered else 0.0,
                'awaiting_review': review, 'near_sla': near, 'items_total': filed_items, 'items_routed': auto}

    def issue_detail(self, issue_id: str) -> dict:
        t = now()
        with self.Session() as db:
            iss = db.get(Issue, issue_id)
            if not iss:
                raise NotFound('issue not found')
            members = sorted(iss.items, key=lambda m: m.created_at)
            row = self._issue_row(iss, t)
            mem = [{'item_id': m.id, 'ticket_no': m.complaint.ticket_no, 'language': m.complaint.language,
                    'channel': m.complaint.channel, 'text_masked': m.complaint.text_masked, 'summary_en': m.summary_en,
                    'place_name': m.place_name, 'created_at': _iso(m.created_at), 'similarity': m.similarity,
                    'priority': m.priority, 'vulnerable': (m.extraction or {}).get('vulnerable', []),
                    **self._evidence(m)} for m in members]
            # complaints per 4 hours since the first report (for the issue chart)
            start = members[0].created_at if members else iss.created_at
            buckets = max(1, int((t - start).total_seconds() // (4 * 3600)) + 1)
            series = [0] * min(buckets, 60)
            for m in members:
                b = int((m.created_at - start).total_seconds() // (4 * 3600))
                series[min(b, len(series) - 1)] += 1
            sims = [m.similarity for m in members if m.similarity is not None]
            dists = []
            from .places import haversine_km
            for m in members:
                if m.lat is not None and iss.lat is not None:
                    dists.append(haversine_km(m.lat, m.lon, iss.lat, iss.lon))
            span_h = (members[-1].created_at - members[0].created_at).total_seconds() / 3600 if len(members) > 1 else 0
            apart = [{'id': o.id, 'label': self._label(o.category, o.subcategory), 'member_count': o.member_count}
                     for o in db.scalars(select(Issue).where(Issue.category == iss.category, Issue.id != iss.id,
                                                             Issue.status.in_(ACTIVE_ISSUE)))
                     if o.place_name == iss.place_name or (o.lat and iss.lat and haversine_km(o.lat, o.lon, iss.lat, iss.lon) < 2)]
            why = {'category': f"{self._label(iss.category)}: {self._label(iss.category, iss.subcategory).lower()} (all {iss.member_count})",
                   'place': f'Within {max(dists):.1f} km of the issue centre' if dists else (iss.place_name or ''),
                   'meaning': f'Similarity {min(sims):.2f} to {max(sims):.2f}' if sims else 'First complaint of this issue',
                   'time': f'All within {span_h:.0f} hours' if span_h else 'Single report so far',
                   'kept_apart': apart}
            updates = [{'at': _iso(u.created_at), 'officer': u.officer, 'text': u.text, 'status': u.status_after}
                       for u in db.scalars(select(IssueUpdate).where(IssueUpdate.issue_id == iss.id).order_by(IssueUpdate.id))]
            fb = db.scalars(select(Feedback).where(Feedback.issue_id == iss.id).order_by(Feedback.id.desc())).all()
            feedback = {**self._feedback_counts(iss),
                        'comments': [{'at': _iso(f.created_at), 'resolved': f.resolved, 'text': f.comment_masked}
                                     for f in fb if f.comment_masked][:10]}
            related = [self._incident_dict(db, x) for x in db.scalars(select(Incident).where(Incident.status != 'rejected'))
                       if iss.id in x.issue_ids]
            return {**row, 'members': mem, 'series_4h': series, 'why_linked': why, 'updates': updates, 'feedback': feedback,
                    'incidents': related, 'eta': self._eta(db, iss.office_id, iss.category, iss.subcategory, t)}

    def _evidence(self, it: Item) -> dict:
        """What the officer needs to see why Arzi decided what it did: the facts with the words behind them, how
        danger words were read, the responsibility rule, and what the citizen answered."""
        payload = it.complaint.payload or {}
        return {'extraction': it.extraction, 'place': it.place, 'safety': (it.triage or {}).get('safety'),
                'rule': (it.route or {}).get('rule'), 'signals': (it.route or {}).get('signals'),
                'checks': (it.route or {}).get('checks') or [],
                'triage_reasons': (it.triage or {}).get('reasons', []), 'asked': payload.get('asked') or [],
                'problem_en': self._label(it.category, it.subcategory)}

    def post_update(self, issue_id: str, officer: str, text: str, status: str, desk: str | None = None) -> dict:
        if status not in ('assigned', 'in_progress', 'resolved'):
            raise ValueError('status must be assigned, in_progress or resolved')
        with self.lock, self.Session() as db:
            iss = db.get(Issue, issue_id)
            if not iss:
                raise NotFound('issue not found')
            self._check_desk(desk, iss.office_id)
            db.add(IssueUpdate(issue_id=iss.id, officer=officer, text=text, status_after=status))
            iss.status = status
            if status == 'resolved':
                iss.resolved_at = now()
            notified = set()
            for m in iss.items:
                if status == 'resolved':
                    m.status = 'resolved'
                c = m.complaint
                if c.id in notified or not c.ticket_no:
                    continue
                notified.add(c.id)
                if status == 'resolved':
                    self._msg(db, c, 'resolved', f'Arzi: आपकी शिकायत {c.ticket_no} हल हो गई है ({text})। बताएँ कि काम ठीक हुआ या नहीं: {self._track_url(c.ticket_no)}')
                else:
                    self._msg(db, c, 'update', f'Arzi: शिकायत {c.ticket_no} पर अपडेट: {text}')
            audit(db, officer, 'issue_update', 'issue', iss.id, {'status': status, 'notified': len(notified)})
            db.commit()
            return {'issue_id': iss.id, 'status': iss.status, 'notified_citizens': len(notified)}

    def clear_emergency(self, issue_id: str, officer: str, reason: str, desk: str | None = None) -> dict:
        """An officer decides an emergency is not one. Only a person can do this, with a written reason, and it
        is logged. The complaints stay urgent (P1). Those with a department stay with it; those that only had the
        duty officer go to review, where a person chooses the office."""
        reason = (reason or '').strip()
        if len(reason) < 10:
            raise ValueError('write a reason (at least 10 characters) for clearing the emergency')
        with self.lock, self.Session() as db:
            iss = db.get(Issue, issue_id)
            if not iss:
                raise NotFound('issue not found')
            self._check_desk(desk, iss.office_id)
            ems = [m for m in iss.items if m.status == 'emergency']
            if not ems:
                raise Conflict('this issue has no emergency to clear')
            stamp = {'by': officer, 'reason': reason, 'at': _iso(now())}
            to_review = []
            for m in ems:
                m.triage = {**(m.triage or {}), 'emergency_cleared': stamp}
                m.priority = 'P1'
                if m.category == EMERGENCY_CAT or not m.office_id or m.office_id == DUTY_OFFICE:
                    m.status, m.lane = 'needs_review', 'review'
                    to_review.append(m)
                else:
                    m.status, m.lane = 'routed', 'route'
            for m in to_review:
                detach(db, m)
                m.category = m.subcategory = None
                m.office_id = None
            db.flush()
            db.refresh(iss)
            if iss.member_count == 0:
                iss.status = 'cleared'
            else:
                iss.priority = issue_priority(iss)
            for c in {m.complaint for m in ems}:
                st = {i.status for i in c.items}
                c.status = 'emergency' if 'emergency' in st else ('needs_review' if st == {'needs_review'} else 'filed')
            db.add(IssueUpdate(issue_id=iss.id, officer='system', status_after=iss.status,
                               text='Checked by an officer: handled as an urgent problem, not an emergency.'))
            audit(db, officer, 'emergency_cleared', 'issue', iss.id,
                  {'reason': reason, 'items': [m.id for m in ems], 'sent_to_review': len(to_review)})
            db.commit()
            return {'issue_id': iss.id, 'status': iss.status, 'priority': iss.priority,
                    'sent_to_review': len(to_review), 'review_items': [m.id for m in to_review], 'logged': True}

    # ================================================================ v0.5: transfers, alerts for the nodal officer, analytics
    def _transfers(self, db) -> dict[str, list[dict]]:
        """Every transfer, from the audit log (the log is the record; no extra table): {issue_id: [moves in order]}."""
        out: dict[str, list[dict]] = {}
        for a in db.scalars(select(AuditLog).where(AuditLog.action == 'issue_transferred').order_by(AuditLog.id)):
            out.setdefault(a.object_id, []).append({**(a.details or {}), 'at': _iso(a.ts), 'by': a.actor})
        return out

    def transfer_issue(self, issue_id: str, officer: str, office_id: str, reason: str, desk: str | None = None) -> dict:
        """'Not our department': the owning desk (or the district cell) moves an issue to another office, with a
        reason. Logged; the citizens are told; the new office gets a fresh time limit; the move is learned."""
        reason = (reason or '').strip()
        if len(reason) < 10:
            raise ValueError('write why it belongs to another office (at least 10 characters)')
        if office_id not in self.router.offices:
            raise ValueError(f'unknown office {office_id!r}')
        with self.lock, self.Session() as db:
            iss = db.get(Issue, issue_id)
            if not iss:
                raise NotFound('issue not found')
            self._check_desk(desk, iss.office_id)
            if iss.status not in ACTIVE_ISSUE:
                raise Conflict(f'this issue is {iss.status}')
            if office_id == iss.office_id:
                raise ValueError('it is already with that office')
            old, new = iss.office_id, self._office(office_id)
            done = db.scalar(select(func.count(AuditLog.id)).where(AuditLog.action == 'issue_transferred',
                                                                   AuditLog.object_id == iss.id)) or 0
            iss.office_id = office_id
            iss.sla_due = now() + timedelta(days=new.get('sla_days', 15))
            told = set()
            for m in iss.items:
                m.office_id = office_id
                c = m.complaint
                if c.ticket_no and c.id not in told:
                    told.add(c.id)
                    self._msg(db, c, 'update', f'Arzi: शिकायत {c.ticket_no} अब {new.get("name_hi") or new["name_en"]} को भेजी गई है।')
            from_name = (self._office(old) or {}).get('short_en', 'no office')
            db.add(IssueUpdate(issue_id=iss.id, officer=officer, status_after=iss.status,
                               text=f'Transferred from {from_name} to {new["short_en"]}: {reason}'))
            audit(db, officer, 'issue_transferred', 'issue', iss.id,
                  {'from': old, 'to': office_id, 'reason': reason, 'transfer_no': done + 1})
            first = next(iter(iss.items), None)
            if first is not None:          # an officer said which office this kind of complaint belongs to
                self._learn(db, first, iss.category, iss.subcategory, office_id, officer, 'reroute')
            db.commit()
            return {'issue_id': iss.id, 'office_id': office_id, 'transfers': done + 1, 'notified_citizens': len(told),
                    'nodal_alert': done + 1 >= 2}

    def _alert_list(self, db, desk: str | None, t: datetime) -> list[dict]:
        moves = self._transfers(db)
        q = select(Issue).where(Issue.status.in_(ACTIVE_ISSUE))
        if desk:
            q = q.where(Issue.office_id == desk)
        out, memo = [], {}
        for iss in db.scalars(q):
            o = self._office(iss.office_id) or {}
            aged, raised, _h = aged_priority(iss.priority, iss.sla_due, o.get('sla_days'), t)
            base = {'issue_id': iss.id, 'label': self._label(iss.category, iss.subcategory), 'place_name': iss.place_name,
                    'office': o.get('short_en'), 'priority': aged}
            mv = moves.get(iss.id, [])
            if len(mv) >= 2:
                chain = [(self._office(mv[0].get('from')) or {}).get('short_en', '?')] + \
                        [(self._office(m.get('to')) or {}).get('short_en', '?') for m in mv]
                out.append({**base, 'kind': 'transfers', 'severity': 3,
                            'text': f'Moved between departments {len(mv)} times: {" → ".join(chain)}'})
            if iss.sla_due and iss.sla_due < t:
                out.append({**base, 'kind': 'overdue', 'severity': 2,
                            'text': f'Past its time limit by {span_en((t - iss.sla_due).total_seconds() / 3600)}'
                                    + (f'; priority raised from {iss.priority} to {aged}' if raised else '')})
            elif iss.sla_due and iss.priority in ('P0', 'P1') and iss.sla_due - t < timedelta(hours=24):
                out.append({**base, 'kind': 'due_soon', 'severity': 1,
                            'text': f'Urgent, and due within {(iss.sla_due - t).total_seconds() / 3600:.0f} hours'})
            if iss.sla_due and iss.sla_due > t:      # (v0.6) similar issues usually take longer than the time left
                eta = self._eta(db, iss.office_id, iss.category, iss.subcategory, t, memo=memo)
                typical = (eta or {}).get('typical_hours')
                if typical is not None and iss.created_at + timedelta(hours=typical) > iss.sla_due:
                    out.append({**base, 'kind': 'likely_late', 'severity': 1,
                                'text': f"Likely to miss its time limit: similar issues at {o.get('short_en')} usually "
                                        f"take {span_en(typical)}, and its limit is in {span_en((iss.sla_due - t).total_seconds() / 3600)}"})
            not_fixed = self._feedback_counts(iss)['not_fixed']
            if not_fixed:
                out.append({**base, 'kind': 'reopened', 'severity': 2,
                            'text': f'{not_fixed} citizen{"s" if not_fixed > 1 else ""} said it is not fixed'})
        out.sort(key=lambda a: (-a['severity'], a['issue_id']))
        return out

    def alerts(self, desk: str | None = None) -> dict:
        """What the district nodal officer should look at now: complaints bouncing between departments (two or more
        transfers), past their time limit, urgent and due within a day, or reopened by citizens."""
        with self.Session() as db:
            items = self._alert_list(db, desk, now())
        counts: dict[str, int] = {}
        for a in items:
            counts[a['kind']] = counts.get(a['kind'], 0) + 1
        return {'alerts': items, 'counts': counts,
                'note': 'For the district nodal officer. In this version alerts are shown here only; sending them by '
                        'SMS is simulated, not connected.'}

    def analytics(self, days: int = 14, desk: str | None = None) -> dict:
        """Per office: open, overdue, resolved in 7 days, median hours to resolve, reopened, transfers in and out;
        complaints per day; the most common problems and places."""
        import statistics
        t = now()
        since, week = t - timedelta(days=days), t - timedelta(days=7)
        with self.Session() as db:
            moves = self._transfers(db)
            issues = [i for i in db.scalars(select(Issue).where(Issue.status.not_in(('merged', 'cleared'))))
                      if not desk or i.office_id == desk]
            rows: dict[str, dict] = {}

            def row(oid):
                return rows.setdefault(oid or '-', {'office_id': oid, 'office': (self._office(oid) or {}).get('short_en', 'No office yet'),
                                                    'open': 0, 'overdue': 0, 'resolved_7d': 0, 'hours': [], 'reopened': 0,
                                                    'transfers_in': 0, 'transfers_out': 0})
            for i in issues:
                r = row(i.office_id)
                if i.status in ACTIVE_ISSUE:
                    r['open'] += 1
                    r['overdue'] += bool(i.sla_due and i.sla_due < t)
                if i.status == 'resolved' and i.resolved_at:
                    r['resolved_7d'] += i.resolved_at >= week
                    r['hours'].append((i.resolved_at - i.created_at).total_seconds() / 3600)
                r['reopened'] += bool(self._feedback_counts(i)['not_fixed'])
            for mv in moves.values():
                for m in mv:
                    if not desk or m.get('from') == desk:
                        row(m.get('from'))['transfers_out'] += 1
                    if not desk or m.get('to') == desk:
                        row(m.get('to'))['transfers_in'] += 1
            for r in rows.values():
                h = r.pop('hours')
                r['median_hours_to_resolve'] = round(statistics.median(h), 1) if h else None
            q = select(Item).where(Item.created_at >= since)
            if desk:
                q = q.where(Item.office_id == desk)
            recent = db.scalars(q).all()
            per_day: dict[str, int] = {}
            for it in recent:
                per_day[it.created_at.date().isoformat()] = per_day.get(it.created_at.date().isoformat(), 0) + 1
            daily = [{'date': (t - timedelta(days=k)).date().isoformat(),
                      'complaints': per_day.get((t - timedelta(days=k)).date().isoformat(), 0)} for k in range(days - 1, -1, -1)]
            probs: dict[str, int] = {}
            for it in recent:
                if it.category:
                    lab = self._label(it.category, it.subcategory)
                    probs[lab] = probs.get(lab, 0) + 1
            places: dict[str, int] = {}
            for i in issues:
                if i.status in ACTIVE_ISSUE and i.place_name:
                    places[i.place_name] = places.get(i.place_name, 0) + i.member_count
        top = lambda d: [{'label': k, 'count': v} for k, v in sorted(d.items(), key=lambda kv: -kv[1])[:6]]  # noqa: E731
        return {'days': days, 'desk': self._office(desk) if desk else None,
                'offices': sorted(rows.values(), key=lambda r: (-r['open'], -r['overdue'], r['office'])),
                'daily': daily, 'top_problems': top(probs), 'top_places': top(places),
                'totals': {'open': sum(r['open'] for r in rows.values()), 'overdue': sum(r['overdue'] for r in rows.values()),
                           'resolved_7d': sum(r['resolved_7d'] for r in rows.values()),
                           'transfers': sum(len(m) for m in moves.values())}}

    def map_data(self, days: float = 7, desk: str | None = None) -> dict:
        t = now()
        since = t - timedelta(days=days)
        with self.Session() as db:
            qi = select(Issue).where(Issue.last_seen >= since, Issue.status.in_(ACTIVE_ISSUE))
            qp = select(Item).where(Item.created_at >= since, Item.lat.is_not(None))
            if desk:
                qi, qp = qi.where(Issue.office_id == desk), qp.where(Item.office_id == desk)
            issues = db.scalars(qi).all()
            points = [{'lat': i.lat, 'lon': i.lon, 'category': i.category} for i in db.scalars(qp)]
            return {'issues': [self._issue_row(i, t) for i in issues if i.lat is not None], 'points': points}

    # ================================================================ officers: human review and learning
    def review_queue(self) -> list[dict]:
        with self.Session() as db:
            items = db.scalars(select(Item).where(Item.status == 'needs_review')).all()
            items.sort(key=lambda i: (-ORDER.index(i.priority), i.created_at))
            out = []
            for it in items:
                route, tri = it.route or {}, it.triage or {}
                similar = [n for n in self.engine.memory.vote(it.knn_text, self.s.knn_k, self.s.knn_min_sim,
                                                               self.s.knn_power).get('neighbours', [])
                           if n.get('source') in ('review', 'reroute')]
                out.append({'item_id': it.id, 'ticket_no': it.complaint.ticket_no, 'created_at': _iso(it.created_at),
                            'priority': it.priority, 'lane': it.lane, 'channel': it.complaint.channel,
                            'language': it.complaint.language, 'text_masked': it.complaint.text_masked,
                            'category': it.category, 'subcategory': it.subcategory,
                            'label': self._label(it.category, it.subcategory), 'place': it.place,
                            'extraction': it.extraction, 'reason': route.get('reason'), 'signals': route.get('signals'),
                            'confidence': route.get('confidence'),
                            'top3': route.get('top3', []), 'triage_reasons': tri.get('reasons', []),
                            'followup': tri.get('followup'), 'redirect': tri.get('redirect'),
                            'emergency_cleared': tri.get('emergency_cleared'), 'safety': tri.get('safety'),
                            'rule': route.get('rule'), 'checks': route.get('checks') or [],
                            'asked': (it.complaint.payload or {}).get('asked') or [],
                            'suggested_issue_id': it.suggested_issue_id, 'similarity': it.similarity,
                            'similar_decisions': similar})
            return out

    def _learn(self, db, it: Item, category: str, subcategory: str | None, office_id: str, reviewer: str,
               source: str) -> str:
        """Learn from a person's decision, with bounded memory (v0.5):
        - a near-copy of a learned example that teaches the same thing is not stored again (the old one is refreshed);
        - a near-copy that teaches something different is retired, because the latest person's decision wins;
        - each problem sub-type keeps at most learn_cap learned examples; the oldest are retired first.
        Retired examples stay in the database (active = False), so nothing a person decided is deleted."""
        text = it.knn_text or it.complaint.text_masked
        mem = self.engine.memory
        vec = self.engine.embedder.embed([text])[0]
        label = (category, subcategory, office_id)
        same, other = [], []
        for _sim, e in mem.near(vec, self.s.learn_dup_sim):
            if e.get('source') in ('review', 'reroute') and e.get('id'):
                (same if (e['category'], e.get('subcategory'), e.get('office_id')) == label else other).append(e['id'])
        if other:
            self._retire(db, other)
        if same:
            old = db.get(Example, same[0])
            old.created_at, old.reviewer = now(), reviewer
            return 'refreshed'
        ex = Example(text=text, category=category, subcategory=subcategory, office_id=office_id,
                     area_type=it.area_type, source=source, reviewer=reviewer, item_id=it.id)
        db.add(ex)
        db.flush()
        mem.add(ex.as_dict(), vector=vec)
        sub = Example.subcategory.is_(None) if subcategory is None else Example.subcategory == subcategory
        ids = db.scalars(select(Example.id).where(Example.active, Example.source.in_(('review', 'reroute')),
                                                  Example.category == category, sub)
                         .order_by(Example.created_at.desc(), Example.id.desc())).all()
        if len(ids) > self.s.learn_cap:
            self._retire(db, ids[self.s.learn_cap:])
        return 'replaced' if other else 'added'

    def _retire(self, db, ids: list[int]) -> None:
        for e in db.scalars(select(Example).where(Example.id.in_(ids))):
            e.active = False
        self.engine.memory.remove(set(ids))

    def _route_item(self, db, it: Item, category: str, subcategory: str | None, office_id: str, reviewer: str) -> None:
        cat_changed = (category, subcategory) != (it.category, it.subcategory)
        it.category, it.subcategory, it.office_id = category, subcategory, office_id
        if it.status != 'emergency':
            it.status = 'routed'
        it.route = {**(it.route or {}), 'manual': True, 'reviewer': reviewer,
                    'chosen': self.router.office(office_id).model_dump()}
        if cat_changed:
            detach(db, it)
        if it.issue_id is None and category and it.area_type in ('urban', 'rural'):
            label = self._label(category, subcategory)
            it.summary_en = f'{label} in {it.place_name}' if it.place_name else label
            vec = self.engine.embedder.embed_one(it.summary_en)
            iss, _a, _s = attach(db, it, vec, self.s, self.engine.embedder.name,
                                 (self._office(office_id) or {}).get('sla_days', 15), self.s.district_code)
            if iss and not iss.office_id:
                iss.office_id = office_id
            if iss:
                INC.suggest_for(db, iss, self.s, self.router.offices,
                                personal=bool((it.extraction or {}).get('personal_case')))
        elif it.issue:
            it.issue.office_id = it.issue.office_id or office_id

    def review_decision(self, item_id: int, action: str, reviewer: str, office_id: str | None = None,
                        category: str | None = None, subcategory: str | None = None, splits: list[dict] | None = None,
                        reason: str = '', question: str | None = None, desk: str | None = None) -> dict:
        if desk:
            raise Forbidden('choosing the office for a complaint is the district grievance cell\'s job; '
                            'switch the console to the district cell to do it')
        with self.lock, self.Session() as db:
            it = db.get(Item, item_id)
            if not it:
                raise NotFound('item not found')
            if it.status not in ('needs_review', 'routed', 'emergency'):
                raise Conflict(f'item is {it.status}')
            was = it.status
            c = it.complaint
            category = category or it.category
            if category and category not in self.lex.categories:
                raise ValueError('unknown category')
            if category and (subcategory is None or self.lex.categories[category].sub(subcategory) is None):
                subcategory = it.subcategory if category == it.category and it.subcategory else self.lex.categories[category].default_sub.id
            suggested = (it.route or {}).get('top3', [])
            if action in ('route', 'reroute'):
                if not office_id or office_id not in self.router.offices:
                    raise ValueError('valid office_id required')
                if not category:
                    raise ValueError('category required')
                self._route_item(db, it, category, subcategory, office_id, reviewer)
                self._learn(db, it, category, subcategory, office_id, reviewer, 'reroute' if was == 'routed' else 'review')
                o = self._office(office_id)
                self._msg(db, c, 'routed', f"Arzi: शिकायत {c.ticket_no} {o['name_hi']} को भेज दी गई है।")
            elif action == 'split':
                if not splits or len(splits) < 2:
                    raise ValueError('split needs at least two parts')
                next_idx = max(i.idx for i in c.items) + 1
                for k, part in enumerate(splits):
                    pc_, oid = part.get('category'), part.get('office_id')
                    if pc_ not in self.lex.categories or oid not in self.router.offices:
                        raise ValueError('each part needs a valid category and office_id')
                    ps = part.get('subcategory')
                    if ps is None or self.lex.categories[pc_].sub(ps) is None:
                        ps = self.lex.categories[pc_].default_sub.id
                    new = Item(complaint_id=c.id, idx=next_idx + k, status='needs_review', lane='review',
                               priority=it.priority, category=None, subcategory=None, place_name=it.place_name,
                               area_type=it.area_type, lat=it.lat, lon=it.lon, summary_en='', summary_hi='',
                               knn_text=part.get('text') or it.knn_text, extraction=it.extraction, place=it.place,
                               triage=it.triage, route={**(it.route or {}), 'split_from': it.id}, created_at=it.created_at)
                    db.add(new)
                    db.flush()
                    self._route_item(db, new, pc_, ps, oid, reviewer)
                    self._learn(db, new, pc_, ps, oid, reviewer, 'review')
                it.status = 'split'
                detach(db, it)
                self._msg(db, c, 'routed', f'Arzi: शिकायत {c.ticket_no} के हिस्से अलग-अलग विभागों को भेजे गए हैं।')
            elif action == 'ask':
                if not question:
                    raise ValueError('question required')
                it.route = {**(it.route or {}), 'asked': question}
                self._msg(db, c, 'question', f'Arzi: शिकायत {c.ticket_no} के बारे में एक सवाल: {question}')
            else:
                raise ValueError('action must be route, reroute, split or ask')
            db.add(ReviewEvent(item_id=it.id, action=action, chosen_office_id=office_id, chosen_category=category,
                               reviewer=reviewer, reason=reason, suggested=suggested))
            audit(db, reviewer, f'review_{action}', 'item', it.id,
                  {'office': office_id, 'category': category, 'was': was, 'reason': reason})
            db.commit()
            return {'item_id': it.id, 'status': it.status, 'office_id': it.office_id, 'issue_id': it.issue_id,
                    'examples_in_memory': len(self.engine.memory.items)}

    # ================================================================ privacy: sealed contact details
    def open_contact(self, item_id: int, officer: str, reason: str, desk: str | None = None) -> dict:
        if len((reason or '').strip()) < 5:
            raise ValueError('a reason is required to see contact details')
        with self.lock, self.Session() as db:
            it = db.get(Item, item_id)
            if not it:
                raise NotFound('item not found')
            self._check_desk(desk, it.office_id, 'this complaint')
            rows = db.scalars(select(VaultEntry).where(VaultEntry.complaint_id == it.complaint_id,
                                                       VaultEntry.type == 'PHONE')).all()
            phones = [self.fernet.decrypt(r.value_enc.encode()).decode() for r in rows]
            audit(db, officer, 'pii_viewed', 'item', it.id, {'reason': reason, 'fields': ['PHONE'] * len(phones)})
            db.commit()
            return {'item_id': it.id, 'phones': phones, 'logged': True}

    # ================================================================ misc
    def offices(self) -> list[dict]:
        return [self._office(oid) for oid in self.router.offices]

    def categories(self) -> list[dict]:
        return [{'id': cid, 'label_en': c.label_en, 'label_hi': c.label_hi, 'offices': self.router.offices_for(cid),
                 'subcategories': [{'id': s.id, 'label_en': s.label_en, 'label_hi': s.label_hi} for s in c.subcategories]}
                for cid, c in self.lex.categories.items()]

    def audit_tail(self, n: int = 50) -> dict:
        with self.Session() as db:
            rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(n)).all()
            return {'chain_ok': verify_audit_chain(db),
                    'entries': [{'id': r.id, 'ts': _iso(r.ts), 'actor': r.actor, 'action': r.action,
                                 'object': f'{r.object_type}:{r.object_id}', 'details': r.details} for r in rows]}

    def health(self) -> dict:
        with self.Session() as db:
            counts = {'complaints': db.scalar(select(func.count(Complaint.id))) or 0,
                      'issues': db.scalar(select(func.count(Issue.id))) or 0,
                      'examples': db.scalar(select(func.count(Example.id))) or 0}
        return {'ok': True, 'llm': self.engine.llm.available, 'llm_model': self.s.llm_model if self.engine.llm.available else None,
                'embedder': self.engine.embedder.name, 'district': self.s.district, 'counts': counts,
                'llm_stats': self.engine.llm.stats,
                'privacy': {'contact_retention_days': self.s.contact_retention_days, 'stored_identifiers': sorted(VAULT_TYPES),
                            'voice_and_photos_kept': False, 'outside_ai_services': self.s.outside_ai_services},
                'ai': {'provider': self.s.ai_provider if self.engine.llm.available else None,
                       'warnings': getattr(self.s, 'warnings', []),
                       'last_speech_error': self.engine.llm.stats.get('last_speech_error'),
                       'speech': self.s.speech_services or ['none: voice notes need a key, or faster-whisper installed'],
                       'embedder': self.engine.embedder.name,
                       'thresholds': ('tuned on the development split' if self.s.thresholds_tuned(self.engine.embedder.name)
                                      else 'provisional: run python -m eval.tune_thresholds and set the values it prints')},
                'auth': self._auth_info(),
                'memory': {**self.engine.memory.size(), 'cap_per_subtype': self.s.learn_cap,
                           'duplicate_similarity': self.s.learn_dup_sim},
                'integration': {'api': '/api/v1/analyze', 'demo_key_enabled': not self.s.partner_keys and self.s.partner_demo_key}}

    def reset(self) -> None:
        from .store import Base
        keep = {'officers'}                                  # officer accounts survive a demo reset
        with self.lock:
            Base.metadata.drop_all(self.db, tables=[t for t in Base.metadata.sorted_tables if t.name not in keep])
            Base.metadata.create_all(self.db)
        self.__init__(self.s, self.engine.llm.client)

    def seed_demo(self) -> dict:
        """File the synthetic demo complaints through the real pipeline, backdated so the dashboard has history."""
        rows = [r for r in json.loads((DATA_DIR / 'demo_complaints.json').read_text(encoding='utf-8')) if 'text' in r]
        filed, t = [], now()
        history = self.seed_history(t) if self.s.demo_history else 0   # (v0.6) resolved issues first
        for r in sorted(rows, key=lambda r: -r.get('hours_ago', 0)):
            at = t - timedelta(hours=r.get('hours_ago', 0))
            d = self.create_draft(r['text'], channel=r.get('channel', 'web'), synthetic=True, at=at,
                                  lat=r.get('lat'), lon=r.get('lon'))
            if not d.get('ticket_no'):
                try:
                    self.confirm_draft(d['draft_id'], insist=r.get('insist', False), at=at)
                except Conflict:
                    continue
            filed.append(d['draft_id'])
        return {'filed': len(filed), 'history': history}

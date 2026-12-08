"""Database models (SQLAlchemy). SQLite by default; set ARZI_DB_URL to a PostgreSQL URL to switch.
At hackathon scale (thousands of complaints) vector search runs in numpy, so pgvector is optional."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Complaint(Base):
    __tablename__ = 'complaints'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    draft_id: Mapped[str] = mapped_column(String(36), unique=True, index=True)
    ticket_no: Mapped[str | None] = mapped_column(String(32), unique=True, index=True, nullable=True)
    status: Mapped[str] = mapped_column(String(32), index=True)
    lane: Mapped[str] = mapped_column(String(16))
    priority: Mapped[str] = mapped_column(String(4))
    channel: Mapped[str] = mapped_column(String(16))
    language: Mapped[str] = mapped_column(String(8))
    case_type: Mapped[str] = mapped_column(String(32))
    extraction_source: Mapped[str] = mapped_column(String(8))
    text_masked: Mapped[str] = mapped_column(Text)
    district: Mapped[str] = mapped_column(String(32), index=True)
    payload: Mapped[dict] = mapped_column(JSON)
    notes: Mapped[list] = mapped_column(JSON, default=list)
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    filed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    items: Mapped[list['Item']] = relationship(back_populates='complaint', order_by='Item.idx', cascade='all, delete-orphan')


class Item(Base):
    """One problem inside a complaint. A letter about water and a street light becomes two items."""
    __tablename__ = 'items'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey('complaints.id'), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24), index=True)
    lane: Mapped[str] = mapped_column(String(16))
    priority: Mapped[str] = mapped_column(String(4), index=True)
    category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    subcategory: Mapped[str | None] = mapped_column(String(32), nullable=True)
    place_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    area_type: Mapped[str] = mapped_column(String(8), default='unknown')
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    office_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    issue_id: Mapped[str | None] = mapped_column(ForeignKey('issues.id'), nullable=True, index=True)
    suggested_issue_id: Mapped[str | None] = mapped_column(String(24), nullable=True)
    similarity: Mapped[float | None] = mapped_column(Float, nullable=True)
    summary_en: Mapped[str] = mapped_column(Text, default='')
    summary_hi: Mapped[str] = mapped_column(Text, default='')
    knn_text: Mapped[str] = mapped_column(Text, default='')
    extraction: Mapped[dict] = mapped_column(JSON)
    place: Mapped[dict] = mapped_column(JSON)
    triage: Mapped[dict] = mapped_column(JSON)
    route: Mapped[dict] = mapped_column(JSON)
    embedding: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    complaint: Mapped[Complaint] = relationship(back_populates='items')
    issue: Mapped['Issue | None'] = relationship(back_populates='items')


class Issue(Base):
    """A live problem: every complaint about the same thing, in the same place, in the same days."""
    __tablename__ = 'issues'
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, index=True)
    district: Mapped[str] = mapped_column(String(32), index=True)
    category: Mapped[str] = mapped_column(String(32), index=True)
    subcategory: Mapped[str | None] = mapped_column(String(32), nullable=True)
    place_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    area_type: Mapped[str] = mapped_column(String(8))
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    office_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    priority: Mapped[str] = mapped_column(String(4))
    status: Mapped[str] = mapped_column(String(16), default='open', index=True)
    member_count: Mapped[int] = mapped_column(Integer, default=0)
    vulnerable_count: Mapped[int] = mapped_column(Integer, default=0)
    centroid: Mapped[list] = mapped_column(JSON)
    embedder: Mapped[str] = mapped_column(String(16))
    summary_en: Mapped[str] = mapped_column(Text, default='')
    summary_hi: Mapped[str] = mapped_column(Text, default='')
    sla_due: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    items: Mapped[list[Item]] = relationship(back_populates='issue')


class Example(Base):
    """Labelled complaints the kNN vote learns from: seed data plus every reviewer decision."""
    __tablename__ = 'examples'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(32))
    subcategory: Mapped[str | None] = mapped_column(String(32), nullable=True)
    office_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    area_type: Mapped[str | None] = mapped_column(String(8), nullable=True)
    source: Mapped[str] = mapped_column(String(16))
    reviewer: Mapped[str | None] = mapped_column(String(64), nullable=True)
    item_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    def as_dict(self) -> dict:
        return {'text': self.text, 'category': self.category, 'subcategory': self.subcategory,
                'office_id': self.office_id, 'area_type': self.area_type, 'source': self.source, 'id': self.id}


class ReviewEvent(Base):
    __tablename__ = 'review_events'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(Integer, index=True)
    action: Mapped[str] = mapped_column(String(16))
    chosen_office_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    chosen_category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    reviewer: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(Text, default='')
    suggested: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class IssueUpdate(Base):
    __tablename__ = 'issue_updates'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    issue_id: Mapped[str] = mapped_column(String(24), index=True)
    officer: Mapped[str] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text)
    status_after: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Feedback(Base):
    """A citizen's answer to "was it fixed?" after an issue is marked resolved. "No" reopens the issue."""
    __tablename__ = 'feedback'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(Integer, index=True)
    ticket_no: Mapped[str] = mapped_column(String(32), index=True)
    issue_id: Mapped[str | None] = mapped_column(String(24), index=True, nullable=True)
    resolved: Mapped[bool] = mapped_column(Boolean)
    comment_masked: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Message(Base):
    """Messages to citizens. SMS and WhatsApp are simulated in the MVP: they are stored and shown."""
    __tablename__ = 'messages'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(Integer, index=True)
    ticket_no: Mapped[str | None] = mapped_column(String(32), nullable=True)
    kind: Mapped[str] = mapped_column(String(16))
    channel: Mapped[str] = mapped_column(String(24), default='sms-simulated')
    language: Mapped[str] = mapped_column(String(8), default='hi')
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class VaultEntry(Base):
    """Personal identifiers, encrypted with a separate key. Never returned by the API."""
    __tablename__ = 'pii_vault'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(Integer, index=True)
    token: Mapped[str] = mapped_column(String(32))
    type: Mapped[str] = mapped_column(String(16))
    value_enc: Mapped[str] = mapped_column(Text)
    key_version: Mapped[int] = mapped_column(Integer, default=1)


class Incident(Base):
    """v0.5: a SUGGESTION that open issues may be one incident (a power cut and no water in the same area), from the
    reviewed links in data/incident_links.yaml. A person confirms or rejects it. Issues are never merged by it."""
    __tablename__ = 'incidents'
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(12))                 # link | backlog
    link_id: Mapped[str] = mapped_column(String(48), index=True)
    issue_ids: Mapped[list] = mapped_column(JSON)
    place_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(12), default='suggested', index=True)   # suggested | confirmed | rejected
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class PartnerRequest(Base):
    """v0.5: one call to POST /api/v1/analyze, kept for 24 hours so a repeated call returns the same answer without
    being analysed again. Holds the response only, whose text is already masked; never the original complaint."""
    __tablename__ = 'partner_requests'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    partner: Mapped[str] = mapped_column(String(48), index=True)
    external_reference: Mapped[str] = mapped_column(String(64), index=True)
    request_hash: Mapped[str] = mapped_column(String(64), index=True)
    response: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class Officer(Base):
    """An officer's account (v0.5): a role and, for a desk, its office. The password is stored only as a hash."""
    __tablename__ = 'officers'
    username: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(16))
    office_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    demo: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sessions_from: Mapped[float | None] = mapped_column(Float, nullable=True)   # sessions issued before this have ended
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AuditLog(Base):
    """Append-only, hash-chained: changing an old entry breaks every later hash."""
    __tablename__ = 'audit_log'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=now)
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(48))
    object_type: Mapped[str] = mapped_column(String(24))
    object_id: Mapped[str] = mapped_column(String(48))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


def audit(session, actor: str, action: str, object_type: str, object_id, details: dict | None = None) -> AuditLog:
    last = session.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(1)).scalar_one_or_none()
    prev = last.hash if last else '0' * 64
    ts = now()
    body = json.dumps([prev, ts.isoformat(), actor, action, object_type, str(object_id), details or {}],
                      ensure_ascii=False, sort_keys=True, default=str)
    entry = AuditLog(ts=ts, actor=actor, action=action, object_type=object_type, object_id=str(object_id),
                     details=details or {}, prev_hash=prev, hash=hashlib.sha256(body.encode()).hexdigest())
    session.add(entry)
    session.flush()
    return entry


def verify_audit_chain(session) -> bool:
    prev = '0' * 64
    for e in session.execute(select(AuditLog).order_by(AuditLog.id)).scalars():
        body = json.dumps([prev, e.ts.isoformat(), e.actor, e.action, e.object_type, e.object_id, e.details or {}],
                          ensure_ascii=False, sort_keys=True, default=str)
        if e.prev_hash != prev or hashlib.sha256(body.encode()).hexdigest() != e.hash:
            return False
        prev = e.hash
    return True


def make_session_factory(db_url: str):
    kw = {'connect_args': {'check_same_thread': False}} if db_url.startswith('sqlite') else {}
    engine = create_engine(db_url, **kw)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False), engine

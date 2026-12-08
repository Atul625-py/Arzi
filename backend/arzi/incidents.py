"""Incident links (v0.5): suggest when open issues may be one incident, across departments.

Issue grouping (cluster.py) joins complaints about the SAME problem. This module looks one level up: two different
problems that are commonly connected (data/incident_links.yaml), open at the same time in the same area, such as a
power cut and no water in Mahanagar. It only suggests. A person confirms or rejects; nothing is merged, no office
changes, and no cause is claimed. A rejected suggestion is not made again for the same issues.

It also notices several people's own cases (never merged with each other) piling up at one office in a short time,
which may mean a processing delay."""
from __future__ import annotations

from datetime import timedelta
from functools import lru_cache

import yaml
from sqlalchemy import func, select

from .config import DATA_DIR
from .places import haversine_km
from .store import Incident, Issue, audit, now

ACTIVE = ('open', 'assigned', 'in_progress')


@lru_cache(maxsize=1)
def links() -> dict:
    return yaml.safe_load((DATA_DIR / 'incident_links.yaml').read_text(encoding='utf-8'))


def _matches(iss: Issue, side: dict) -> bool:
    return iss.category == side['category'] and side.get('subcategory', '*') in ('*', iss.subcategory)


def near(a: Issue, b: Issue, r_urban: float, r_rural: float) -> str | None:
    """How the two places are close, in words, or None."""
    if a.place_name and b.place_name:
        if a.place_name == b.place_name:
            return f'Both in {a.place_name}'
        for x, y in ((a.place_name, b.place_name), (b.place_name, a.place_name)):
            if x.endswith(', ' + y):
                return f'{x} is in {y}'
    if a.lat is not None and b.lat is not None:
        d = haversine_km(a.lat, a.lon, b.lat, b.lon)
        limit = r_rural if 'rural' in (a.area_type, b.area_type) else r_urban
        if d <= limit:
            return f'{d:.1f} km apart'
    return None


def _gap_words(a: Issue, b: Issue) -> str:
    hours = abs((a.created_at - b.created_at).total_seconds()) / 3600
    if hours < 1:
        return 'First reported within the same hour'
    if hours < 48:
        return f'First reported {hours:.0f} hours apart'
    return f'First reported {hours / 24:.0f} days apart'


def _next_id(db, code: str) -> tuple[str, int]:
    seq = (db.scalar(select(func.max(Incident.seq))) or 0) + 1
    return f'INC-{code}-{seq:04d}', seq


def _upsert(db, kind: str, rule: dict, issue_ids: list[str], place: str | None, evidence: list[str], code: str):
    """Add to a live suggestion for the same link that already holds one of these issues, or make a new one.
    A suggestion an officer rejected is never made again for issues it held."""
    rows = db.scalars(select(Incident).where(Incident.link_id == rule['id'])).all()
    ids = set(issue_ids)
    if any(r.status == 'rejected' and ids <= set(r.issue_ids) for r in rows):
        return None
    live = next((r for r in rows if r.status != 'rejected' and ids & set(r.issue_ids)), None)
    t = now()
    if live:
        merged = list(dict.fromkeys(list(live.issue_ids) + issue_ids))
        if merged != list(live.issue_ids):
            live.issue_ids, live.updated_at = merged, t
            # a backlog's evidence is its current count; a link keeps what each pair added (at most 6 lines)
            live.evidence = evidence if kind == 'backlog' else list(dict.fromkeys(list(live.evidence) + evidence))[:6]
            audit(db, 'system', 'incident_grew', 'incident', live.id, {'issues': merged})
        return live
    iid, seq = _next_id(db, code)
    inc = Incident(id=iid, seq=seq, kind=kind, link_id=rule['id'], issue_ids=issue_ids, place_name=place,
                   evidence=evidence, status='suggested', created_at=t, updated_at=t)
    db.add(inc)
    db.flush()
    audit(db, 'system', 'incident_suggested', 'incident', iid, {'link': rule['id'], 'issues': issue_ids})
    return inc


def suggest_for(db, iss: Issue, settings, offices: dict, personal: bool = False) -> list[str]:
    """Look for incidents this issue may belong to. Returns the ids of suggestions made or grown."""
    if iss.status not in ACTIVE or not iss.category:
        return []
    cfg = links()
    window = timedelta(days=float(cfg.get('window_days', 7)))
    out = []
    for link in cfg.get('links', []):
        for side, other in (('a', 'b'), ('b', 'a')):
            if not _matches(iss, link[side]):
                continue
            want = link[other]
            q = select(Issue).where(Issue.status.in_(ACTIVE), Issue.category == want['category'], Issue.id != iss.id,
                                    Issue.district == iss.district)
            if want.get('subcategory', '*') != '*':
                q = q.where(Issue.subcategory == want['subcategory'])
            for o in db.scalars(q):
                if abs(o.last_seen - iss.last_seen) > window:
                    continue
                where = near(iss, o, settings.cluster_radius_km_urban, settings.cluster_radius_km_rural)
                if not where:
                    continue
                pair = sorted([iss, o], key=lambda i: i.created_at)
                names = [(offices.get(i.office_id) or {}).get('short_en') or i.office_id or 'no office yet' for i in pair]
                evidence = [where, _gap_words(*pair)]
                if names[0] != names[1]:
                    evidence.append(f'Two offices: {names[0]} and {names[1]}')
                inc = _upsert(db, 'link', link, [i.id for i in pair], iss.place_name or o.place_name, evidence,
                              settings.district_code)
                if inc and inc.id not in out:
                    out.append(inc.id)
    if personal:
        for b in cfg.get('backlogs', []):
            if iss.category != b['category'] or not iss.office_id:
                continue
            since = now() - timedelta(days=float(b.get('window_days', 14)))
            same = [i for i in db.scalars(select(Issue).where(Issue.status.in_(ACTIVE), Issue.category == b['category'],
                                                              Issue.office_id == iss.office_id, Issue.created_at >= since))
                    if any((m.extraction or {}).get('personal_case') for m in i.items)]
            if len(same) >= int(b.get('min_cases', 3)):
                office = (offices.get(iss.office_id) or {}).get('short_en') or iss.office_id
                same.sort(key=lambda i: i.created_at)
                evidence = [f"{len(same)} people's own cases at {office} in the last {b.get('window_days', 14):g} days",
                            'Each case stays a separate issue; only the pattern is suggested']
                inc = _upsert(db, 'backlog', b, [i.id for i in same], None, evidence, settings.district_code)
                if inc and inc.id not in out:
                    out.append(inc.id)
    return out


def rule_of(inc: Incident) -> dict:
    cfg = links()
    pool = cfg.get('links', []) + cfg.get('backlogs', [])
    return next((r for r in pool if r['id'] == inc.link_id), {'id': inc.link_id, 'label_en': inc.link_id})

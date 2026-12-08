"""Issue clustering: a complaint joins a live issue only if the problem type, the place and the time
all match AND the meaning is similar. Borderline matches are suggested to the officer, never merged.

v0.5: a person's own case (their pension, their land record) is never merged with other people's cases, because
two such complaints are not the same problem. It gets an issue of its own, unless its words say the problem is
shared (a pension camp not held, "sabhi logon ki pension"), and nothing else joins it."""
from __future__ import annotations

from datetime import timedelta

import numpy as np
from sqlalchemy import func, select

from .lexicon import get_lexicon
from .places import haversine_km
from .store import Issue, Item, now
from .text import tokenize
from .triage import ORDER, higher, raise_one

BIG_ISSUE = 5     # this many linked complaints raises an issue's priority one level


def next_issue_id(session, code: str) -> tuple[str, int]:
    seq = (session.execute(select(func.max(Issue.seq))).scalar() or 0) + 1
    return f'ISS-{code}-{seq:04d}', seq


def candidates(session, item: Item, district: str, window_h: float, r_urban: float, r_rural: float):
    since = now() - timedelta(hours=window_h)
    q = select(Issue).where(Issue.district == district, Issue.category == item.category,
                            Issue.subcategory == item.subcategory, Issue.status != 'resolved', Issue.last_seen >= since)
    out = []
    for iss in session.execute(q).scalars():
        if item.lat is None or iss.lat is None:
            if item.place_name and item.place_name == iss.place_name:
                out.append((0.0, iss))
            continue
        d = haversine_km(item.lat, item.lon, iss.lat, iss.lon)
        if d <= (r_rural if item.area_type == 'rural' else r_urban):
            out.append((d, iss))
    return out


def is_personal(item: Item) -> bool:
    """A person's own case: an individual subcategory, with no words saying many people are affected."""
    lex = get_lexicon()
    if not lex.is_individual(item.category, item.subcategory):
        return False
    if (item.extraction or {}).get('scale') in ('several_households', 'neighbourhood'):
        return False
    return lex.collective_hit(tokenize(item.knn_text or '')) is None


def _personal_issue(iss: Issue) -> bool:
    return any((m.extraction or {}).get('personal_case') for m in iss.items)


def own_priority(iss: Issue) -> str:
    """The priority the problem has on its own merits: the most urgent of its complaints, before any raise for
    the number of reports."""
    members = [m.priority for m in iss.items]
    return max(members, key=ORDER.index) if members else iss.priority


def issue_priority(iss: Issue) -> str:
    p = own_priority(iss)
    if iss.member_count >= BIG_ISSUE and p != 'P0':
        p = higher(p, raise_one(p))
    return p


def find_best(session, item: Item, vec: np.ndarray, settings, embedder_name: str) -> tuple[Issue | None, float]:
    """Most similar open issue that passes the problem-type, place and time filters."""
    best, best_sim = None, -1.0
    if not item.category or item.area_type not in ('urban', 'rural') or is_personal(item):
        return None, best_sim
    for _d, iss in candidates(session, item, settings.district, settings.cluster_window_h,
                              settings.cluster_radius_km_urban, settings.cluster_radius_km_rural):
        if iss.embedder != embedder_name or iss.id == item.issue_id or _personal_issue(iss):
            continue
        if item.office_id and iss.office_id and item.office_id != iss.office_id:
            continue    # one issue has one owner: a city road and the national highway through it are two problems
        sim = float(np.dot(vec, np.asarray(iss.centroid, dtype=np.float32)))
        if sim > best_sim:
            best, best_sim = iss, sim
    return best, best_sim


def detach(session, item: Item) -> None:
    """Remove an item from its issue (used when a reviewer corrects the category)."""
    iss = item.issue
    if iss is None:
        return
    item.issue_id = None
    iss.member_count = max(0, iss.member_count - 1)
    if iss.member_count == 0:
        iss.status = 'merged'
    session.flush()


def attach(session, item: Item, vec: np.ndarray, settings, embedder_name: str, office_sla_days: int,
           code: str, at=None) -> tuple[Issue | None, str, float | None]:
    """Returns (issue, action, similarity) with action attached | created | suggested | skipped.
    An emergency always gets an issue, so an officer can open it: without a known place it gets one of its
    own (never merged, because nothing says two such reports are the same event)."""
    placed = item.area_type in ('urban', 'rural')
    if not item.category or (not placed and item.status != 'emergency'):
        return None, 'skipped', None
    merge_t, hint_t = settings.cluster_thresholds.get(embedder_name, (0.8, 0.7))
    if is_personal(item):
        item.extraction = {**(item.extraction or {}), 'personal_case': True}
    best, best_sim = find_best(session, item, vec, settings, embedder_name) if placed else (None, -1.0)
    t = at or now()
    if best is not None and best_sim >= merge_t:
        n = best.member_count
        c = (np.asarray(best.centroid, dtype=np.float32) * n + vec) / (n + 1)
        best.centroid = (c / (np.linalg.norm(c) or 1.0)).tolist()
        if item.lat is not None and best.lat is not None:
            best.lat = (best.lat * n + item.lat) / (n + 1)
            best.lon = (best.lon * n + item.lon) / (n + 1)
        best.member_count = n + 1
        parent = (item.place or {}).get('parent')
        if item.place_name != best.place_name and parent and best.place_name and \
                (best.place_name == parent or best.place_name.endswith(', ' + parent)):
            best.place_name = parent           # complaints from several sectors: name the locality
        best.vulnerable_count += 1 if item.extraction.get('vulnerable') else 0
        best.last_seen = max(best.last_seen, t)
        item.issue_id, item.similarity = best.id, round(best_sim, 3)
        session.flush()
        session.refresh(best)
        best.priority = issue_priority(best)
        return best, 'attached', best_sim
    iid, seq = next_issue_id(session, code)
    iss = Issue(id=iid, seq=seq, district=settings.district, category=item.category, subcategory=item.subcategory,
                place_name=item.place_name, area_type=item.area_type, lat=item.lat, lon=item.lon,
                office_id=item.office_id, priority=item.priority, status='open', member_count=1,
                vulnerable_count=1 if item.extraction.get('vulnerable') else 0, centroid=vec.tolist(),
                embedder=embedder_name, summary_en=item.summary_en, summary_hi=item.summary_hi,
                sla_due=t + timedelta(days=office_sla_days), created_at=t, last_seen=t)
    session.add(iss)
    item.issue_id = iid
    action = 'created'
    if best is not None and best_sim >= hint_t:
        item.suggested_issue_id, item.similarity = best.id, round(best_sim, 3)
        action = 'suggested'
    session.flush()
    return iss, action, (best_sim if best is not None else None)

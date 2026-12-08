"""Time to fix and ageing (v0.6, built at the hackathon on the night of 8 to 9 December 2026).

Two small rules that an officer or a citizen can check by hand:

- **Time to fix.** How long similar issues took: past issues at the same office with the same problem, widening to
  the same kind of problem and then the whole office when fewer than ETA_MIN_RESOLVED were resolved, over the last
  ETA_WINDOW_DAYS. Issues still open count as "not fixed yet" (a Kaplan-Meier estimate), so the slow cases are not
  left out and the estimate is not too rosy. Shown as a range beside the official time limit, never as a promise.
  It looks for neighbours on the fields that decide how long a fix takes (office, problem, time), not on the
  complaint's wording, which says little about the time to fix.
- **Ageing.** An issue past its time limit goes up one priority level, and past twice the limit one more, but never
  above P1: P0 stays for danger to life, set only by the safety rules or a person."""
from __future__ import annotations

from datetime import datetime, timedelta

from .triage import ORDER          # ['P3', 'P2', 'P1', 'P0'], least to most urgent

ETA_WINDOW_DAYS = 90
ETA_MIN_RESOLVED = 5
AGE_CAP = 'P1'
NEARBY_DAYS = 30


def km_quantiles(cases: list[tuple[float, bool]]) -> dict | None:
    """Kaplan-Meier over (hours, resolved) pairs: the hours by which a quarter, half and three quarters of the
    issues were resolved. None for a share the curve never reaches (too many still open)."""
    events = sum(1 for _h, done in cases if done)
    if not cases or not events:
        return None
    cases = sorted((max(0.0, h), done) for h, done in cases)
    at_risk, s, i = len(cases), 1.0, 0
    reached = {0.25: None, 0.5: None, 0.75: None}
    while i < len(cases):
        h, d, c = cases[i][0], 0, 0
        while i < len(cases) and cases[i][0] == h:
            d, c = d + cases[i][1], c + (not cases[i][1])
            i += 1
        if d:
            s *= 1 - d / at_risk
            for q in reached:
                if reached[q] is None and 1 - s >= q - 1e-9:
                    reached[q] = h
        at_risk -= d + c
    return {'q25': reached[0.25], 'q50': reached[0.5], 'q75': reached[0.75], 'cases': len(cases), 'resolved': events}


def aged_priority(priority: str, sla_due: datetime | None, sla_days: float | None, t: datetime,
                  active: bool = True) -> tuple[str, int, float]:
    """(priority after ageing, levels raised, hours past the time limit). One level once past the limit, a second
    once past twice the limit, never above P1, and never for a resolved issue."""
    if not active or not sla_due or t <= sla_due or priority not in ORDER or ORDER.index(priority) >= ORDER.index(AGE_CAP):
        return priority, 0, max(0.0, (t - sla_due).total_seconds() / 3600) if sla_due and t > sla_due else 0.0
    over = t - sla_due
    period = timedelta(days=sla_days or 15)
    steps = min(2, 1 + int(over / period))
    p = priority
    for _ in range(steps):
        if ORDER.index(p) < ORDER.index(AGE_CAP):
            p = ORDER[ORDER.index(p) + 1]
    return p, ORDER.index(p) - ORDER.index(priority), over.total_seconds() / 3600


def span_en(hours: float | None) -> str:
    """'10 hours', '1 day', '4 days'."""
    if hours is None:
        return '?'
    if hours < 36:
        n = max(1, round(hours))
        return f'{n} hour{"s" if n != 1 else ""}'
    n = round(hours / 24)
    return f'{n} day{"s" if n != 1 else ""}'


def age_reason(before: str, after: str, hours_over: float, sla_days: float | None) -> str:
    return (f'Raised from {before} to {after}: {span_en(hours_over)} past its {sla_days or 15}-day time limit '
            f'(one level past the limit, two past twice the limit, never above {AGE_CAP})')

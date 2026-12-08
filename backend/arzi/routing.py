"""Routing: closed responsibility rules choose the office; two independent signals must agree before routing
happens automatically. Otherwise a person picks from the top three suggestions.

v0.5: a rule can depend on facts the citizen said or answered (the kind of road), and every decision carries the
rule's id, its reason, what it rests on and whether that is a public source (data/routing.yaml)."""
from __future__ import annotations

from functools import lru_cache

import yaml

from .config import DATA_DIR
from .schemas import IssueX, OfficeChoice, PlaceMatch, RouteDecision

CONF_MAP = {'high': 0.9, 'medium': 0.7, 'low': 0.4}


class Router:
    def __init__(self, data_dir=DATA_DIR):
        self.offices: dict = yaml.safe_load((data_dir / 'offices.yaml').read_text(encoding='utf-8'))
        rt = yaml.safe_load((data_dir / 'routing.yaml').read_text(encoding='utf-8'))
        self.rows: list[dict] = rt['rows']
        self.fallback: str = rt['fallback_office']
        self.office_category: dict[str, str] = {}
        ids = set()
        for r in self.rows:
            assert r.get('id') and r['id'] not in ids, f'routing.yaml: every rule needs a unique id ({r})'
            ids.add(r['id'])
            r.setdefault('when', {})
            for oid in r['offices']:
                assert oid in self.offices, f'routing.yaml names unknown office {oid}'
                self.office_category.setdefault(oid, r['category'])
        self.rules = {r['id']: r for r in self.rows}

    def office(self, oid: str, reason: str = '', category: str | None = None) -> OfficeChoice:
        o = self.offices[oid]
        return OfficeChoice(office_id=oid, office_name=o['name_en'], office_name_hi=o.get('name_hi', ''),
                            office_short=o.get('short_en', ''), department=o.get('department', ''),
                            officer_role=o.get('officer_role', ''), sla_days=int(o.get('sla_days', 15)),
                            helpline=o.get('helpline'), verified=bool(o.get('verified')), reason=reason,
                            category=category or self.office_category.get(oid))

    def offices_for(self, category: str) -> list[str]:
        """Every office the routing table lists for a category, best first (for reviewer dropdowns)."""
        out: list[str] = []
        for r in self.rows:
            if r['category'] == category:
                for oid in r['offices']:
                    if oid not in out:
                        out.append(oid)
        return out

    def match(self, category: str | None, subcategory: str | None, area: str, facts: dict | None = None) -> dict | None:
        """The most specific rule for this problem, area and set of known facts."""
        if not category or area not in ('urban', 'rural'):
            return None
        facts = facts or {}
        best, best_rank = None, -1
        for r in self.rows:
            if r['category'] != category:
                continue
            if r['subcategory'] not in ('*', subcategory) or r['area'] not in ('*', area):
                continue
            if any(facts.get(k) != v for k, v in r['when'].items()):
                continue
            rank = len(r['when']) * 4 + (r['subcategory'] != '*') * 2 + (r['area'] != '*')
            if rank > best_rank:
                best, best_rank = r, rank
        return best

    def lookup(self, category: str | None, subcategory: str | None, area: str,
               facts: dict | None = None) -> tuple[list[str], str]:
        r = self.match(category, subcategory, area, facts)
        return (r['offices'], r['why']) if r else ([], '')

    def depends_on(self, category: str | None, subcategory: str | None, area: str, facts: dict | None = None) -> list[str]:
        """Facts that some rule for this problem depends on and that are not known yet (e.g. the kind of road)."""
        facts, out = facts or {}, []
        for r in self.rows:
            if r['category'] == category and r['subcategory'] in ('*', subcategory) and r['area'] in ('*', area):
                for k in r['when']:
                    if facts.get(k) is None and k not in out:
                        out.append(k)
        return out

    @staticmethod
    def facts(issue: IssueX) -> dict:
        return {'road_type': getattr(issue, 'road_type', None)}

    def rule_info(self, r: dict, depends: list[str] | None = None) -> dict:
        return {'id': r['id'], 'why': r['why'], 'basis': r.get('basis'), 'verified': bool(r.get('verified')),
                'review': bool(r.get('review')), 'note': r.get('note'), 'depends_on': depends or []}

    def deciding_missing(self, row: dict | None, category: str | None, subcategory: str | None, area: str,
                         facts: dict) -> list[str]:
        """Unknown facts that would change the office: a more specific rule on that fact names another office."""
        if not row:
            return []
        out = []
        for k in self.depends_on(category, subcategory, area, facts):
            for r in self.rows:
                if (r['category'] == category and r['subcategory'] in ('*', subcategory) and r['area'] in ('*', area)
                        and k in r['when'] and (r['offices'][:1] != row['offices'][:1] or r.get('review'))):
                    out.append(k)
                    break
        return out

    def conflicts(self, category: str | None, subcategory: str | None, area: str, facts: dict) -> list[str]:
        """Rules that match equally well but name different first offices: unresolved administrative ambiguity."""
        if not category or area not in ('urban', 'rural'):
            return []
        ranked = []
        for r in self.rows:
            if (r['category'] == category and r['subcategory'] in ('*', subcategory) and r['area'] in ('*', area)
                    and all(facts.get(k) == v for k, v in r['when'].items())):
                ranked.append((len(r['when']) * 4 + (r['subcategory'] != '*') * 2 + (r['area'] != '*'), r))
        if not ranked:
            return []
        top = max(x for x, _ in ranked)
        best = [r for x, r in ranked if x == top]
        return [r['id'] for r in best] if len({r['offices'][0] for r in best}) > 1 else []

    def _checks(self, issue: IssueX, place: PlaceMatch, area: str, row: dict | None, chosen, extractor: str,
                reading: dict, threshold: float, facts: dict, lab) -> list[dict]:
        """Adaptive routing (v0.5): the decision is the list of checks that passed, not a combined score."""
        cat, out = issue.category, []

        def chk(cid, ok, text, warn=False):
            out.append({'id': cid, 'ok': bool(ok), 'warn': bool(warn), 'text': text})

        grounded = bool(cat) and (extractor != 'llm' or any(e.field == 'category' for e in issue.evidence))
        chk('evidence', grounded, f'The problem ({lab(cat).lower()}) is supported by the complaint\'s own words'
            if grounded else ('Problem not clear' if not cat else 'No words in the complaint support the problem type'))
        agreement, critic = reading.get('agreement'), reading.get('critic') or {}
        quote = f' ("{critic["quote"]}")' if critic.get('quote') else ''
        if agreement == 'rules_only':
            sure = issue.category_confidence in ('high', 'medium')
            chk('readers', sure, 'Keyword rules only (AI off): a clear match' if sure else
                'Keyword rules only (AI off): a weak match, so a person checks')
        elif agreement == 'agree':
            chk('readers', True, 'The AI and the keyword rules name the same problem')
        elif agreement == 'critic_ai':
            chk('readers', True, f'The AI and the keyword rules differed; the AI critic upheld the AI reading{quote}')
        elif agreement == 'critic_rules':
            chk('readers', True, f'The AI and the keyword rules differed; the AI critic chose the keyword reading{quote}')
        else:
            chk('readers', False, 'The AI and the keyword rules name different problems'
                + (', and the AI critic could not settle it' if agreement == 'critic_unsure' else ''))
        placed = area != 'unknown' and place.score >= threshold
        chk('place', placed, f'Place known: {place.name} ({area})' if placed else
            'Place not recognised, so the jurisdiction is unknown')
        chk('office', chosen is not None, f'Office in the responsibility registry: {chosen.office_name}' if chosen else
            'No responsibility rule names an office for this problem here')
        rule_ok = bool(row) and not row.get('review')
        chk('rule', rule_ok, f"Rule {row['id']} allows automatic routing" if rule_ok else
            (f"Rule {row['id']} needs a person to confirm: {row['why']}" if row else 'No responsibility rule applies'))
        missing = self.deciding_missing(row, cat, issue.subcategory, area, facts)
        if missing:
            names = ', '.join(m.replace('_', ' ') for m in missing)
            if (row or {}).get('if_missing', 'assume') == 'officer':
                chk('facts', False, f'Not stated: {names}. It decides the office, and rule {row["id"]} sends such '
                    'cases to the nodal officer')
            else:
                chk('facts', True, f'Ownership assumed: the {names} is not stated, so the usual owner gets it and can '
                    'transfer it', warn=True)
        else:
            chk('facts', True, 'Every fact that decides the office is known')
        clash = self.conflicts(cat, issue.subcategory, area, facts)
        chk('conflict', not clash, 'No two rules disagree' if not clash else
            f'Rules {" and ".join(clash)} name different offices: unresolved responsibility')
        return out

    def decide(self, issue: IssueX, place: PlaceMatch, knn: dict, threshold: float, labels: dict,
               extractor: str = 'llm', reading: dict | None = None, mode: str = 'adaptive') -> RouteDecision:
        cat = issue.category
        p_model = CONF_MAP.get(issue.category_confidence, 0.4) if cat else 0.0
        knn_top = knn.get('top')
        p_knn = float(knn.get('shares', {}).get(cat, 0.0)) if cat else 0.0
        agree = bool(cat) and knn_top == cat
        area = place.area_type if place.area_type in ('urban', 'rural') else 'unknown'
        place_score = place.score if area != 'unknown' else 0.0
        facts = self.facts(issue)
        row = self.match(cat, issue.subcategory, area, facts)
        offices, why = (row['offices'], row['why']) if row else ([], '')
        chosen = self.office(offices[0], why, cat) if offices else None
        needs_person = bool(row and row.get('review'))
        lab = lambda c: labels.get(c, c or 'unclear')  # noqa: E731
        checks: list[dict] = []
        if mode == 'legacy':      # v0.4 gate, kept only so the evaluation can compare
            conf = round(min(p_model, p_knn) * place_score, 3)
            auto = agree and chosen is not None and conf >= threshold and not needs_person
            if not cat:
                reason = 'Problem not clear'
            elif area == 'unknown':
                reason = 'Place not recognised, so the jurisdiction is unknown'
            elif not agree:
                reason = (f"Signals disagree: the {'model' if extractor == 'llm' else 'rules'} say {lab(cat)}, "
                          f"similar past complaints say {lab(knn_top)}")
            elif conf < threshold:
                reason = f'Confidence {conf:.2f} is below the threshold {threshold:.2f}'
            elif needs_person:
                reason = f"Rule {row['id']} needs a person to confirm: {row['why']}"
            else:
                reason = f"Both signals say {lab(cat)}; place matched: {place.name} ({area})"
        else:
            if reading is None:   # direct callers (tests): the old two-signal meaning of agreement
                reading = {'agreement': 'agree' if agree else ('rules_only' if extractor != 'llm' else 'disagree')}
            checks = self._checks(issue, place, area, row, chosen, extractor, reading, threshold, facts, lab)
            auto = all(c['ok'] for c in checks)
            conf = round(sum(c['ok'] for c in checks) / len(checks), 2)     # share of checks passed, for display only
            failed = [c['text'] for c in checks if not c['ok']]
            assumed = [c['text'] for c in checks if c['warn']]
            reason = failed[0] if failed else ('All checks passed' + (f'. {assumed[0]}' if assumed else ''))

        # top three suggestions for the reviewer, each with a reason and the category it stands for
        cands: list[OfficeChoice] = []
        seen = set()

        def add(oid, r, c=None):
            if oid and oid not in seen and oid in self.offices and len(cands) < 3:
                seen.add(oid)
                cands.append(self.office(oid, r, c))

        areas = [area] if area != 'unknown' else ['urban', 'rural']
        for a in areas:
            offs, w = self.lookup(cat, issue.subcategory, a, facts)
            for oid in offs:
                add(oid, w if len(areas) == 1 else f'{w} (if {a})', cat)
        if knn_top and knn_top != cat:
            for a in areas:
                offs, w = self.lookup(knn_top, None, a)
                if offs:
                    add(offs[0], f'Similar past complaints were about {lab(knn_top).lower()}', knn_top)
        for oid, _share in sorted(knn.get('office_votes', {}).items(), key=lambda kv: -kv[1]):
            add(oid, 'Similar labelled complaints went to this office')
        add(self.fallback, 'The district grievance cell can assign it')

        # p_knn = the kNN's support for the reader's category (used in the gate);
        # knn_top_share = the kNN's support for its own top category (what reviewers see beside it)
        knn_top_share = float(knn.get('shares', {}).get(knn_top, 0.0)) if knn_top else 0.0
        signals = {'mode': mode, 'agreement': (reading or {}).get('agreement'), 'critic': (reading or {}).get('critic'),
                   'extractor': extractor, 'model_category': cat, 'p_model': p_model, 'knn_category': knn_top,
                   'p_knn': round(p_knn, 3), 'knn_top_share': round(knn_top_share, 3),
                   'knn_neighbours': knn.get('n', 0), 'place': place.name,
                   'place_score': round(place_score, 3), 'area_type': area, 'agree': agree, 'threshold': threshold}
        rule = self.rule_info(row, self.depends_on(cat, issue.subcategory, area, facts)) if row else None
        return RouteDecision(auto=auto, confidence=conf, reason=reason, signals=signals,
                             chosen=chosen if auto else None, top3=cands, rule=rule, checks=checks)


@lru_cache(maxsize=1)
def get_router() -> Router:
    return Router()

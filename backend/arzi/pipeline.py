"""The Arzi pipeline: mask -> extract -> place -> triage -> kNN vote -> routing gate.

analyse() has no side effects, so the citizen can see and correct the read-back before anything is
filed. Filing, clustering and messages happen in service.py."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import questions as Q
from .config import Settings, settings as default_settings
from .embed import make_embedder
from .extract import run_extraction
from .critic import settle
from .guard import neutralize
from .lexicon import get_lexicon
from .llm import LLMClient
from .memory import ExampleMemory
from .pii import MaskResult, mask
from .places import get_gazetteer
from .routing import get_router
from .schemas import IssueX, ProcessedComplaint, ProcessedIssue
from .store import now
from .rules_extract import extract_rules
from .safety import assess
from .text import tokenize
from .triage import ORDER, triage_issue


@dataclass
class Analysis:
    complaint: ProcessedComplaint
    mask: MaskResult
    notes: list[str] = field(default_factory=list)
    knn: list[dict] = field(default_factory=list)
    knn_texts: list[str] = field(default_factory=list)


def _issue_text(text: str, ix: IssueX) -> str:
    quotes = [e.quote for e in ix.evidence if e.field in ('category', 'subcategory', 'ask')]
    return ' '.join(quotes) or ix.summary_en or text


class Engine:
    def __init__(self, settings: Settings = default_settings, llm_client=None):
        self.s = settings
        self.lex = get_lexicon()
        self.gaz = get_gazetteer()
        self.router = get_router()
        self.llm = LLMClient(settings, client=llm_client)
        self.embedder = make_embedder(settings, self.llm.client if self.llm.available else None)
        self.memory = ExampleMemory(self.embedder)
        self.labels = {cid: c.label_en for cid, c in self.lex.categories.items()}

    def _compose_summary(self, ix: IssueX, place) -> None:
        cat = self.lex.categories.get(ix.category) if ix.category else None
        sub = cat.sub(ix.subcategory) if cat else None
        en = sub.label_en if sub else 'Problem not clear'
        hi = sub.label_hi if sub else 'समस्या स्पष्ट नहीं'
        if place.name:
            en, hi = f'{en} in {place.name}', f'{place.name_hi or place.name}: {hi}'
        if ix.duration_days:
            d = ix.duration_days
            en += f', {d:g} day{"s" if d != 1 else ""}' if d >= 1 else ', since today'
            hi += f', {d:g} दिन से' if d >= 1 else ', आज से'
        ix.summary_en, ix.summary_hi = en, hi

    def analyse(self, text: str, channel: str = 'web', lat: float | None = None, lon: float | None = None,
                answers: dict | None = None) -> Analysis:
        """answers: the citizen's answers to Arzi's questions ({question_id: option}), applied as facts."""
        m = mask(text)        # fails closed: if this raises, nothing is sent anywhere
        examples = self.memory.few_shot(m.text) if self.llm.available else []
        x, source, notes = run_extraction(m.text, self.llm, self.lex, self.gaz, examples)
        reading = {'agreement': 'rules_only'}
        if source == 'llm' and self.s.routing_mode != 'legacy':
            # second reader: the keyword rules, free and independent of the AI; the critic only when they differ
            agreement, chosen, info = settle(self.llm, m.text, x, extract_rules(m.text, self.lex), self.labels)
            if agreement == 'critic_rules':
                x, source = chosen, 'rules'
            if info:
                notes = notes + [f"AI critic ({agreement.replace('critic_', '')}): {info.get('reason') or info.get('error', '')}"]
            reading = {'agreement': agreement, 'critic': info or None}
        ignored = neutralize(m.text)[1]
        if ignored:
            notes = notes + [f'ignored instructions written inside the complaint: "{" / ".join(ignored)}"']
        tokens = tokenize(m.text)
        safety = assess(m.text, self.lex, tokens)
        cats = [i.category for i in x.issues]
        processed, knns, knn_texts = [], [], []
        answers = answers or {}
        for idx, ix in enumerate(x.issues):
            ix = x.issues[idx] = Q.apply_answers(ix, answers, idx)     # the citizen's answers are facts
            place, _ = self.gaz.resolve(m.text, ix.place_text, lat, lon)
            if source == 'rules':
                self._compose_summary(ix, place)
            knn_text = m.text if len(x.issues) == 1 else _issue_text(m.text, ix)
            knn = self.memory.vote(knn_text, self.s.knn_k, self.s.knn_min_sim, self.s.knn_power)
            ctx = dict(tokens=tokens, idx=idx, cats=cats, case_type=x.case_type, place=place, knn=knn, source=source,
                       safety=safety, danger=x.danger, text=m.text, reading=reading)
            tri, route = self._decide(ix, answers, **ctx)
            if not tri.ask and tri.lane in ('route', 'review') and Q.asked_count(answers) < Q.MAX_QUESTIONS:
                self._choose_question(tri, ix, answers, ctx)
            processed.append(ProcessedIssue(extraction=ix, place=place, triage=tri, route=route))
            knns.append(knn)
            knn_texts.append(knn_text)

        lanes = [p.triage.lane for p in processed]
        if 'emergency' in lanes:
            lane, status = 'emergency', 'emergency'
        elif all(lane_ == 'redirect' for lane_ in lanes):
            lane, status = 'redirect', 'redirect_suggested'
        elif 'clarify' in lanes:
            lane, status = 'clarify', 'needs_clarification'
        elif len(processed) > 1:
            lane, status = 'split', 'filed'
        else:
            lane, status = lanes[0], 'filed'
        pc = ProcessedComplaint(ticket_no='', created_at=now().isoformat(timespec='seconds'), channel=channel,
                                language=x.language, text_masked=m.text, pii=m.public_items(), case_type=x.case_type,
                                extraction_source=source, status=status, lane=lane, issues=processed)
        return Analysis(complaint=pc, mask=m, notes=notes, knn=knns, knn_texts=knn_texts)

    def _decide(self, ix: IssueX, answers: dict, *, tokens, idx, cats, case_type, place, knn, source, safety, danger, text,
                reading=None):
        tri = triage_issue(tokens, ix, idx, cats, case_type, place, self.lex, self.s.place_threshold, text=text,
                           safety=safety, answers=answers, danger=danger)
        route = self.router.decide(ix, place, knn, self.s.gate_threshold, self.labels, source, reading=reading,
                                   mode=self.s.routing_mode)
        if tri.lane == 'route' and not route.auto:
            tri.lane = 'review'
        return tri, route

    @staticmethod
    def _outcome(tri, route) -> tuple[str | None, str, str]:
        office = route.chosen.office_id if route.chosen else (route.top3[0].office_id if route.top3 else None)
        return office, tri.priority, tri.lane

    def _choose_question(self, tri, ix: IssueX, answers: dict, ctx: dict) -> None:
        """Try every answer to every open question through the same rules; ask the one whose answers would change
        the decision most (office > lane > priority). Nothing changes: no question."""
        best = None
        for qid in Q.DECISION_ORDER:
            key = Q.key_for(qid, ctx['idx'])
            if key in answers or not Q.applicable(qid, ix, self.lex):
                continue
            effects = []
            for opt in Q.options(qid, ctx['place'].area_type):
                trial = {**answers, key: str(opt['id'])}
                t2, r2 = self._decide(Q.apply_answers(ix, trial, ctx['idx']), trial, **ctx)
                office, priority, lane = self._outcome(t2, r2)
                effects.append({'option': str(opt['id']), 'office': office, 'priority': priority, 'lane': lane})
            sc = Q.score(effects)
            if sc and (best is None or sc > best[0]):
                best = (sc, qid, key, effects)
        if best:
            _sc, qid, key, effects = best
            tri.ask, tri.ask_effects = key, effects
            tri.ask_why = Q.explain(qid, effects, self.router.offices)

    def quick_look(self, text: str, lat: float | None = None, lon: float | None = None) -> dict:
        """Instant, free preview while the citizen types: keyword rules only, nothing saved, never calls the AI.
        The full reading (AI when available, kNN, routing gate) happens only when the citizen presses continue."""
        m = mask(text)
        x = extract_rules(m.text, self.lex)
        tokens = tokenize(m.text)
        safety = assess(m.text, self.lex, tokens)
        cats = [i.category for i in x.issues]
        out = []
        for idx, ix in enumerate(x.issues):
            place, _ = self.gaz.resolve(m.text, ix.place_text, lat, lon)
            tri = triage_issue(tokens, ix, idx, cats, x.case_type, place, self.lex, self.s.place_threshold, text=m.text,
                               safety=safety)
            out.append({'extraction': ix, 'place': place, 'triage': tri})
        return {'language': x.language, 'case_type': x.case_type, 'issues': out, 'pii_found': len(m.items)}

    @staticmethod
    def top_priority(pc: ProcessedComplaint) -> str:
        return max((p.triage.priority for p in pc.issues), key=ORDER.index)

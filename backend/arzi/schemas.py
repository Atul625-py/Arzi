"""The shared contract. Every lane builds against these models, and the API returns them as JSON."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel

Category = Literal['water_supply', 'electricity', 'sanitation', 'drainage_sewer', 'roads', 'street_lighting',
                   'ration_pds', 'pensions_welfare', 'land_revenue', 'public_health']
CaseType = Literal['grievance', 'emergency', 'rti', 'court_case', 'suggestion', 'job_or_aid_request',
                   'employee_service_matter', 'corruption', 'land_encroachment', 'central_or_other_state', 'unclear']
Scale = Literal['individual', 'several_households', 'neighbourhood', 'unknown']
Vulnerable = Literal['elderly', 'children', 'disability', 'pregnant', 'sick']
Confidence = Literal['high', 'medium', 'low']
# the kind of road decides who owns it (routing.yaml): a city lane is the Nagar Nigam's, a national highway NHAI's
RoadType = Literal['lane', 'main_road', 'highway', 'national_highway', 'state_highway', 'village_road']
Priority = Literal['P0', 'P1', 'P2', 'P3']
Lane = Literal['emergency', 'redirect', 'split', 'clarify', 'join_issue', 'route', 'review']
AreaType = Literal['urban', 'rural', 'unknown']
Status = Literal['filed', 'needs_clarification', 'redirect_suggested', 'emergency']


# ---------------------------------------------------------------- what the LLM returns (strict JSON schema)
class Critique(BaseModel):
    """The AI critic's answer (v0.5): which of two readings fits the complaint, and the words that decide it."""
    choice: Literal['A', 'B', 'unsure']
    reason: str
    quote: str


class Evidence(BaseModel):
    field: str
    quote: str


class IssueX(BaseModel):
    category: Optional[Category]
    category_confidence: Confidence
    subcategory: Optional[str]
    place_text: Optional[str]
    duration_days: Optional[float]
    scale: Scale
    vulnerable: list[Vulnerable]
    ask: Optional[str]
    summary_en: str
    summary_hi: str
    evidence: list[Evidence]
    road_type: Optional[RoadType] = None     # v0.5: only for road problems, only when the complaint says it


class Danger(BaseModel):
    """The AI's own reading of "is anyone in danger right now?". It can only raise urgency (see triage.py)."""
    now: Literal['yes', 'no', 'unsure']
    quote: Optional[str]


class Extraction(BaseModel):
    case_type: CaseType
    language: Literal['hi', 'hi-Latn', 'en', 'mixed']
    issues: list[IssueX]
    missing: list[str]
    danger: Optional[Danger] = None      # filled by the AI only; the keyword rules leave it empty


class ExtractionLLM(Extraction):
    """What the model must return: the same contract, with the danger reading required."""
    danger: Danger


# ---------------------------------------------------------------- what the pipeline adds
class PlaceMatch(BaseModel):
    query: str = ''
    name: Optional[str] = None
    name_hi: Optional[str] = None
    kind: Optional[str] = None
    parent: Optional[str] = None
    area_type: AreaType = 'unknown'
    district: Optional[str] = None
    lgd_code: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    score: float = 0.0


class OfficeChoice(BaseModel):
    office_id: str
    office_name: str
    office_name_hi: str = ''
    office_short: str = ''
    category: Optional[str] = None   # the problem type this suggestion stands for
    department: str = ''
    officer_role: str = ''
    sla_days: int = 15
    helpline: Optional[str] = None
    verified: bool = False
    reason: str = ''


class RouteDecision(BaseModel):
    auto: bool
    confidence: float
    reason: str
    signals: dict
    chosen: Optional[OfficeChoice]
    top3: list[OfficeChoice]
    rule: Optional[dict] = None      # v0.5: {id, why, basis, verified, review, note, depends_on}
    checks: list[dict] = []          # v0.5 adaptive routing: [{id, ok, warn, text}], the reasons for auto or not


class Triage(BaseModel):
    lane: Lane
    priority: Priority
    rule_priority: Optional[Priority] = None
    emergency_type: Optional[str] = None
    contacts: list[str] = []
    needs_confirmation: bool = False
    reasons: list[str] = []
    followup: Optional[dict] = None   # {field, hi, en}: one question to ask the citizen
    redirect: Optional[dict] = None
    safety: Optional[dict] = None     # how each safety-rule phrase was read (now, possible, past, denied)
    ask: Optional[str] = None         # id of a question whose answer would change the decision (questions.py)
    ask_why: Optional[dict] = None    # {en, hi}: why Arzi asks, from what each answer would change
    ask_effects: list[dict] = []      # [{option, office, priority, lane}]: the decision each answer would lead to


class ProcessedIssue(BaseModel):
    extraction: IssueX
    place: PlaceMatch
    triage: Triage
    route: RouteDecision
    issue_id: Optional[str] = None
    cluster_action: Optional[str] = None  # attached | suggested | created
    similarity: Optional[float] = None


class ProcessedComplaint(BaseModel):
    ticket_no: str
    created_at: str
    channel: str
    language: str
    text_masked: str
    pii: list[dict]  # [{token, type}]: the original values stay in the vault, never in API responses
    case_type: str
    extraction_source: Literal['llm', 'rules']
    status: Status
    lane: Lane
    issues: list[ProcessedIssue]

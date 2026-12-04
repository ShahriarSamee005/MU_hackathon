"""Domain models: every model in SCHEMA.md §1, plus the status and event-type names from SCHEMA.md §2.

Field names and types follow SCHEMA.md exactly; change them only through a [CONTRACT] commit (RULES.md §4).
Pydantic v2 is allowed only in this module (SCHEMA.md §1).

Where SCHEMA.md writes an inline object (e.g. `list[{id, kind, text}]`), it is a small named model here with
exactly those fields (EvidenceText, CommitInfo, GuardrailVerdict, FailureModeReading, IntentReading, FieldChange,
TierResult). Every model forbids unknown keys, so ModelOutput rejects the forbidden keys
(autonomy_level, approve, execute, confidence, probability) at validation.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional, get_args

from pydantic import BaseModel, ConfigDict


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ── Input records ─────────────────────────────────────────────
class RequestObservation(_Record):
    id: str
    timestamp: datetime
    route: str
    service: str
    outcome: Literal["success", "error"]
    attempt_number: int
    is_canary: bool
    mesh_rejected: bool
    latency_ms: int


class MetricSeries(_Record):
    id: str
    name: str
    labels: dict[str, str]
    window_start: datetime
    window_end: datetime
    value: float


class LogLine(_Record):
    id: str
    timestamp: datetime
    service: str
    level: str
    message: str
    trace_id: Optional[str]
    response_flags: Optional[str] = None
    upstream_cluster: Optional[str] = None
    request_id: Optional[str] = None
    reporter: Optional[str] = None


class TraceSpan(_Record):
    id: str
    trace_id: str
    span_id: str
    parent_span_id: Optional[str]
    service: str
    span_kind: Literal["SERVER", "CLIENT", "INTERNAL"]
    status_code: Literal["OK", "ERROR", "UNSET"]
    attributes: dict


class ConfigRevision(_Record):
    id: str
    repository: str
    path: str
    object_kind: str
    object_name: str
    field: str
    previous_value: str
    current_value: str
    commit_sha: str
    author: str
    committed_at: datetime
    message: str
    is_emergency: bool
    merged_at: Optional[datetime] = None
    synced_at: Optional[datetime] = None
    author_type: Literal["human", "bot", "unknown"] = "unknown"   # derived, see SCHEMA §6


class ChangeEvent(_Record):
    id: str
    source: Literal["git", "gitops", "k8s_audit", "feature_flag"]
    at: datetime
    summary: str
    raw: dict                                                       # display + "sources searched"


class ScenarioData(_Record):
    scenario_id: str
    title: str
    reading: str
    window_start: datetime
    window_end: datetime
    rps: int
    decision_time: datetime
    context: dict
    requests: list[RequestObservation]
    metrics: list[MetricSeries]
    logs: list[LogLine]
    spans: list[TraceSpan]
    revisions: list[ConfigRevision]
    change_events: list[ChangeEvent]


# ── Lifecycle names (SCHEMA §2) ───────────────────────────────
IncidentStatus = Literal["DETECTED", "ATTRIBUTING", "ATTRIBUTED", "NEEDS_REVIEW", "PLANNING", "AWAITING_APPROVAL",
                         "EXECUTING", "VERIFYING", "RESOLVED", "ESCALATED", "NO_PAGE"]
EventType = Literal[
    # statement Section 9
    "incident_detected", "indicator_computed", "cause_attributed", "cause_declined", "severity_changed",
    "plan_proposed", "approval_requested", "action_executed", "action_replayed", "action_refused",
    "recovery_verified", "incident_resolved", "incident_escalated",
    # Sardar additions
    "no_page_recorded", "guardrail_rejected", "injection_flagged", "ai_unavailable", "ai_analysis_recorded",
    "correction_recorded", "autonomy_changed", "kill_switch_changed", "closure_refused", "verification_failed",
    "incident_reopened",
    # proposed [CONTRACT] addition (P3): a human's approve / reject / escalate decision on a plan or action
    "approval_recorded",
]
INCIDENT_STATUSES: tuple[str, ...] = get_args(IncidentStatus)
EVENT_TYPES: tuple[str, ...] = get_args(EventType)

LadderLevel = Literal["retry_with_backoff", "refresh", "circuit_break", "fall_back", "roll_back", "quarantine",
                      "escalate"]
AutonomyLevel = Literal["L0", "L1", "L2", "L3"]


# ── Observe output ────────────────────────────────────────────
class ExclusionResult(_Record):
    rule_id: str
    enabled: bool
    removed: int
    sli_without_rule: float
    explain: str


class TierResult(_Record):
    tier: int
    factor: float
    long: str
    short: str
    fires: bool


class BurnResult(_Record):
    short_window: str
    long_window: str
    short_burn: float
    long_burn_sustained: float
    long_burn_clean_prior: float
    long_burn_used: float
    assumption: str
    single_window_burn: float
    tiers: list[TierResult]


class RetryStats(_Record):
    upstream_rq_total: int
    upstream_rq_retry: int
    failed_attempt_rate: float
    attempts_per_failed_request: float
    load_amplification: float


class ObserveResult(_Record):
    raw_total: int
    raw_errors: int
    raw_error_rate: float
    exclusions: list[ExclusionResult]
    user_visible_total: int
    user_visible_errors: int
    user_visible_error_rate: float
    sli: float
    objective: float
    budget_total: float
    budget_consumed: int
    budget_consumed_pct: float
    budget_remaining_pct: float
    burn: BurnResult
    metric_path_error_rate: Optional[float]
    path_mismatch_warning: Optional[str]
    canary_health: Optional[float]
    shed_rate: Optional[float]
    retry: Optional[RetryStats]
    is_burning: bool


# ── Attribute output ──────────────────────────────────────────
class EvidenceRef(_Record):
    kind: Literal["metric", "log", "span", "revision", "change_event"]
    id: str
    note: str


class FieldChange(_Record):
    field: str
    previous_value: str
    current_value: str


class Candidate(_Record):
    commit_sha: Optional[str]
    object_kind: str
    object_name: str
    fields: list[FieldChange]
    mechanism_match: bool
    location_match: bool
    direction_match: bool
    minutes_before_decision: Optional[float]
    score_tuple: list[int]
    ruled_out_reason: Optional[str]


class Attribution(_Record):
    outcome: Literal["attributed", "ranked", "abstained"]
    mechanism: Optional[str]                 # "UO","UH","UT","URX","RL","UC","UPSTREAM_5XX","CANARY"
    failing_edge: Optional[str]              # "payments-api -> ledger-service"
    object_kind: Optional[str]
    object_name: Optional[str]
    fields: list[FieldChange]
    change_event: Optional[str]
    author: Optional[str]
    author_type: Optional[str]
    change_age_minutes: Optional[float]
    evidence: list[EvidenceRef]
    ruled_out: list[Candidate]
    ranked: list[Candidate]
    missing_evidence: list[str]
    wording: Literal["caused_by", "correlated_with"]


class Impact(_Record):
    severity: Literal["SEV-1", "SEV-2", "SEV-3", "UNATTRIBUTED"]
    severity_reason: str
    blast_radius: list[str]
    user_visible_requests: int
    user_visible_error_rate: float
    internal_error_rate: Optional[float]
    amplification: Optional[float]


# ── Decide / act ──────────────────────────────────────────────
class PlannedAction(_Record):
    action_id: str
    ladder_level: LadderLevel
    action: str
    target: str
    field: Optional[str]
    to_value: Optional[str]
    idempotency_class: Literal["idempotent", "non_idempotent", "irreversible"]
    reversible: bool
    reversibility_note: str
    blast_radius: str
    autonomy_required: AutonomyLevel
    requires_approval: bool
    idempotency_key: str


class GuardResult(_Record):
    guard: str
    verdict: Literal["pass", "refuse"]
    reason: str
    detail: dict


class RemediationPlan(_Record):
    plan_id: str
    incident_id: str
    actions: list[PlannedAction]
    guard_results: dict[str, list[GuardResult]]          # by action_id
    status: Literal["proposed", "awaiting_approval", "approved", "rejected", "executed", "escalated"]
    edited_by: Optional[str]
    edit_note: Optional[str]


class ActionRecord(_Record):
    action_id: str
    plan_id: str
    incident_id: str
    idempotency_key: str
    actor: str
    executed_at: datetime
    before: dict
    after: dict
    outcome: Literal["applied", "refused", "failed"]
    simulated: bool = True


class Verification(_Record):
    cause_removed: bool
    symptom_resolved: bool
    post_action_burn: float
    note: str
    verified_at: datetime


# ── AI ────────────────────────────────────────────────────────
class EvidenceText(_Record):
    id: str
    kind: str
    text: str


class CommitInfo(_Record):
    sha: str
    author: str
    author_type: str
    age_minutes: float
    message: str


class ReasoningInput(_Record):
    incident_id: str
    attribution: Attribution
    candidates: list[Candidate]
    evidence_texts: list[EvidenceText]
    commits: list[CommitInfo]
    allowed_ladder_levels: list[str]


class FailureModeReading(_Record):
    mode: str
    evidence_ids: list[str]


class IntentReading(_Record):
    reading: Literal["mistake", "deliberate_mitigation", "routine", "unclear"]
    cues: list[str]
    evidence_ids: list[str]


class ModelOutput(_Record):
    """Validated model output. Unknown keys are rejected, which covers the FORBIDDEN keys in SCHEMA §1
    (autonomy_level, approve, execute, confidence %, probability); the policy guardrail names the layer."""
    failure_mode_reading: FailureModeReading
    intent: IntentReading
    narrative: str                       # <= 120 words, plain English (checked by the output guardrail)
    unknowns: list[str]
    suggested_ladder_level: str
    injection_suspected: bool
    injection_excerpt: Optional[str]


class GuardrailVerdict(_Record):
    layer: str
    verdict: str
    reason: str


class TrajectoryStep(_Record):
    step: int
    incident_id: str
    at: datetime
    tool: str
    args_digest: str
    result_summary: str
    guardrail: list[GuardrailVerdict]
    duration_ms: int
    tokens: Optional[int]

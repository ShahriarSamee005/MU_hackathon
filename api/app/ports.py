"""Ports (TECHSPEC.md §3). typing.Protocol only; adapters implement them, the domain depends on them.

| Port            | Adapters                                   |
|-----------------|--------------------------------------------|
| TelemetrySource | fixture_telemetry, advanced_fixture        |
| ChangeSource    | fixture_telemetry, advanced_fixture        |
| Reasoning       | groq_reasoning, rules_reasoning, fault_reasoning |
| Remediation     | sim_cluster                                |
| Store           | sqlite_store                               |
| Clock           | fixture_clock                              |

Which adapter runs is chosen in config (agent.yaml reasoning.adapter, slo.yaml reading); swapping one is a
config change only. RawModelOutput and ActionResult are the two port-level result types TECHSPEC §3 names
that SCHEMA.md §1 does not define; they are small and stay here, outside the contract.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional, Protocol

from app.domain.models import (
    ActionRecord, ConfigRevision, ObserveResult, PlannedAction, ReasoningInput, RemediationPlan, ScenarioData,
    TrajectoryStep,
)


class ScenarioNotFound(LookupError):
    """The scenario id is not in this source. The API answers 404 NOT_FOUND with the id; never substitute one."""

    def __init__(self, scenario_id: str, where: str):
        super().__init__(f"scenario {scenario_id!r} not found in {where}")
        self.scenario_id = scenario_id


class TelemetryUnavailable(RuntimeError):
    """A fixture could not be read or failed a check. Nothing from it is returned (fail closed).
    The API answers 503 SOURCE_UNAVAILABLE naming the source."""


@dataclass(frozen=True)
class ScenarioListing:
    """One row of GET /scenarios (SCHEMA.md §4.1)."""
    id: str
    title: str
    reading_available: tuple[str, ...]


class TelemetrySource(Protocol):
    def load(self, scenario_id: str) -> ScenarioData: ...
    def scenarios(self) -> list[ScenarioListing]: ...


class ChangeSource(Protocol):
    def changes(self, scenario_id: str) -> list[ConfigRevision]: ...


class Clock(Protocol):
    def now(self) -> datetime: ...


# ── Reasoning ─────────────────────────────────────────────────
@dataclass(frozen=True)
class RawModelOutput:
    """What a Reasoning adapter returns BEFORE the output guardrail. raw_text is untrusted until it parses and
    validates as ModelOutput. error is set when the adapter could not produce output (timeout, bad key ...);
    the pipeline then records ai_unavailable, keeps the input and falls back to rules (TECHSPEC §12.2)."""
    adapter: str                       # "llm" | "rules" | "fault"
    raw_text: str
    model: Optional[str] = None
    tokens: Optional[int] = None
    error: Optional[str] = None


class Reasoning(Protocol):
    def analyse(self, bundle: ReasoningInput) -> RawModelOutput: ...


# ── Remediation ───────────────────────────────────────────────
@dataclass(frozen=True)
class ActionResult:
    """Outcome of Remediation.apply. simulated is always True for sim_cluster (shown as "simulated" in the UI)."""
    applied: bool
    before: dict[str, Any]
    after: dict[str, Any]
    simulated: bool = True
    dry_run: bool = False
    note: str = ""


class Remediation(Protocol):
    def apply(self, action: PlannedAction, dry_run: bool) -> ActionResult: ...
    def observe_after(self, action: PlannedAction) -> ObserveResult: ...


# ── Store (SCHEMA §3 tables) ──────────────────────────────────
@dataclass
class IncidentRow:
    """One row of the incidents table (SCHEMA §3). snapshot holds {observe, attribution, impact, ai, plan,
    verification} as plain JSON-ready dicts."""
    id: str
    scenario_id: str
    reading: str
    status: str
    created_at: datetime
    updated_at: datetime
    snapshot: dict[str, Any] = field(default_factory=dict)
    severity: Optional[str] = None
    severity_reason: Optional[str] = None
    autonomy_level: str = "L1"
    manual_review: bool = False
    retries_used: int = 0
    budget_consumed: Optional[int] = None
    budget_consumed_pct: Optional[float] = None


@dataclass(frozen=True)
class EventRow:
    """One row of the append-only events table (SCHEMA §3). event_type is one of models.EVENT_TYPES."""
    entity_id: str
    event_type: str
    actor: str
    at: datetime
    incident_id: Optional[str] = None
    note: Optional[str] = None
    before: Optional[dict[str, Any]] = None
    after: Optional[dict[str, Any]] = None
    id: Optional[int] = None


class Store(Protocol):
    # incidents
    def create_incident(self, row: IncidentRow) -> IncidentRow: ...
    def get_incident(self, incident_id: str) -> Optional[IncidentRow]: ...
    def list_incidents(self, status: Optional[str] = None, severity: Optional[str] = None) -> list[IncidentRow]: ...
    def update_incident(self, row: IncidentRow) -> None: ...
    # history: append-only, never updated or deleted
    def append_event(self, event: EventRow) -> EventRow: ...
    def events(self, entity_id: str) -> list[EventRow]: ...
    # plans and actions
    def save_plan(self, plan: RemediationPlan) -> None: ...
    def get_plan(self, plan_id: str) -> Optional[RemediationPlan]: ...
    def action_by_key(self, idempotency_key: str) -> Optional[ActionRecord]: ...
    def save_action(self, record: ActionRecord) -> None: ...        # idempotency_key is UNIQUE
    # approvals and corrections
    def save_approval(self, plan_id: str, action_id: Optional[str], decision: str, actor: str, role: str,
                      rationale: Optional[str], at: datetime) -> None: ...
    def approvals(self, plan_id: str) -> list[dict[str, Any]]: ...
    def save_correction(self, incident_id: str, kind: str, before: Any, after: Any, actor: str,
                        rationale: Optional[str], at: datetime) -> None: ...
    # agent trajectory
    def append_trajectory(self, step: TrajectoryStep) -> None: ...
    def trajectory(self, incident_id: str) -> list[TrajectoryStep]: ...
    # LLM cache, keyed by sha256 of the canonical input
    def llm_cache_get(self, input_hash: str) -> Optional[str]: ...
    def llm_cache_put(self, input_hash: str, adapter: str, model: Optional[str], output_raw: str,
                      created_at: datetime) -> None: ...

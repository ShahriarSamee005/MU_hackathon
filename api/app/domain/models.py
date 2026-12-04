"""Domain models: SCHEMA.md §1, "Input records" section.

Field names and types follow SCHEMA.md exactly; change them only through a [CONTRACT] commit (RULES.md §4).
Pydantic v2 is allowed only in this module (SCHEMA.md §1).

TODO(A0): add the Observe, Attribute, Decide/act and AI models from SCHEMA.md §1 below this section.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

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

"""Observe: the honest SLI, its exclusions, the error budget and the burn (TECHSPEC.md §5). Pure Python.
Owner: Person A.

    recompute(scenario_data, settings) -> ObserveResult

* Exclusions are Specification objects built from config (slo.yaml exclusions: id, enabled, match). A match maps
  request fields to values; a field may carry an operator suffix: _gt, _gte, _lt, _lte, _ne
  (e.g. attempt_number_gt: 1). Rules run in config order; a request removed by an earlier rule is not counted
  again by a later one. Each rule reports how many it removed and the SLI with that rule switched off.
* SLI = successful user-visible requests / user-visible requests, for the configured service.
* Budget: budget_total = window_days * 86400 * rps * (1 - objective); the incident consumes its user-visible
  errors. rps is the fixture's stated rate (falls back to config).
* Metric path (TECHSPEC §5.4): the same rate from the edge counters (http_requests_total /
  http_requests_errors_total with source = measured_at), with the exclusions applied through their metric
  equivalents (METRIC_EQUIVALENTS). If the two paths differ by more than 0.5 percentage points: a warning.
* Extras: canary_health, shed_rate, RetryStats (when upstream_rq_total and upstream_rq_retry exist).
* Mesh counter path (Part II files: counters, no per-request rows): the service's user requests are what the mesh
  reports arriving at it (istio_requests_total, reporter=destination) plus its outbound calls that failed with 5xx
  (reporter=source or waypoint): a failed upstream call is a failed user request, the success count already
  excludes it. Per-pod and per-route series are breakdowns and are not added again. Requests shed by the local
  limiter (429 or flag RL) are removed by the mesh-local-rate-limit rule; canary and retried attempts cannot be
  separated in these counters, and that is stated.

Nothing here reads files or config: the caller passes ObserveSettings, so changing the objective recomputes from
the same ScenarioData without re-reading the fixtures (TECHSPEC §5.6).
"""
from __future__ import annotations

import operator
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

from app.domain.burn import TierConfig, compute_burn
from app.domain.models import (
    ExclusionResult, MetricSeries, ObserveResult, RequestObservation, RetryStats, ScenarioData,
)

PATH_MISMATCH_PP = 0.5           # percentage points (TECHSPEC §5.4)

_OPS: dict[str, tuple[Callable[[Any, Any], bool], str]] = {
    "_gte": (operator.ge, ">="), "_lte": (operator.le, "<="), "_gt": (operator.gt, ">"),
    "_lt": (operator.lt, "<"), "_ne": (operator.ne, "!="),
}
_REQUEST_FIELDS = set(RequestObservation.model_fields)

# How each request-level exclusion shows up in the edge counters (statement Appendix B / A.3):
#   a canary-routed request carries rollout="canary"; a request shed by the mesh's local rate limiter is answered
#   429 (status="429"); edge counters count user requests, not attempts, so retried attempts are never in them.
METRIC_EQUIVALENTS: dict[str, Optional[tuple[str, str]]] = {
    "is_canary": ("rollout", "canary"),
    "mesh_rejected": ("status", "429"),
    "attempt_number": None,
}
EDGE_TOTAL, EDGE_ERRORS = "http_requests_total", "http_requests_errors_total"
RQ_TOTAL, RQ_RETRY = "envoy_cluster_upstream_rq_total", "envoy_cluster_upstream_rq_retry"


@dataclass(frozen=True)
class ExclusionConfig:
    id: str
    enabled: bool
    match: dict[str, Any]


@dataclass(frozen=True)
class ObserveSettings:
    """Everything Observe needs from config, as plain values (built by app.config.observe_settings)."""
    service: str
    measured_at: Optional[str]
    objective: float
    window_days: int
    rps: int
    exclusions: tuple[ExclusionConfig, ...]
    ladder: tuple[TierConfig, ...]
    long_window_assumption: str = "sustained"


# ── Specification ─────────────────────────────────────────────
@dataclass(frozen=True)
class _Condition:
    field: str
    op: Callable[[Any, Any], bool]
    symbol: str
    value: Any

    def test(self, req: RequestObservation) -> bool:
        return bool(self.op(getattr(req, self.field), self.value))


@dataclass
class ExclusionSpec:
    id: str
    enabled: bool
    conditions: list[_Condition] = field(default_factory=list)

    @classmethod
    def from_config(cls, cfg: ExclusionConfig) -> "ExclusionSpec":
        if not cfg.match:
            raise ValueError(f"exclusion {cfg.id!r} has an empty match")
        conditions = []
        for key, value in cfg.match.items():
            name, op, symbol = key, operator.eq, "="
            for suffix, (fn, sym) in _OPS.items():
                if key.endswith(suffix) and key[: -len(suffix)] in _REQUEST_FIELDS:
                    name, op, symbol = key[: -len(suffix)], fn, sym
                    break
            if name not in _REQUEST_FIELDS:
                raise ValueError(f"exclusion {cfg.id!r}: {key!r} is not a request field "
                                 f"(allowed: {sorted(_REQUEST_FIELDS)}, optional suffix {sorted(_OPS)})")
            conditions.append(_Condition(name, op, symbol, value))
        return cls(cfg.id, cfg.enabled, conditions)

    def matches(self, req: RequestObservation) -> bool:
        return all(c.test(req) for c in self.conditions)

    def describe(self) -> str:
        return " and ".join(f"{c.field} {c.symbol} {_fmt(c.value)}" for c in self.conditions)

    def explain(self, removed: int) -> str:
        return f"removed {removed:,} requests: {self.id} ({self.describe()})"

    def metric_equivalent(self) -> Optional[tuple[str, str]]:
        """(label, value) the rule maps to in edge counters, when it is a single boolean-true condition."""
        if len(self.conditions) == 1 and self.conditions[0].symbol == "=" and self.conditions[0].value is True:
            return METRIC_EQUIVALENTS.get(self.conditions[0].field)
        return None


def _fmt(v: Any) -> str:
    return str(v).lower() if isinstance(v, bool) else str(v)


# ── partition ─────────────────────────────────────────────────
def _partition(requests: list[RequestObservation], hits: list[list[bool]], active: list[bool]):
    """Assign each request to the first ACTIVE rule it matches. Returns (kept_errors, kept_total, removed)."""
    removed = [0] * len(active)
    errors = total = 0
    for req, row in zip(requests, hits):
        for i, (on, hit) in enumerate(zip(active, row)):
            if on and hit:
                removed[i] += 1
                break
        else:
            total += 1
            errors += req.outcome == "error"
    return errors, total, removed


def _sli(errors: int, total: int) -> float:
    return 1.0 if total == 0 else 1.0 - errors / total


# ── metric path ───────────────────────────────────────────────
def metric_path_rate(metrics: Iterable[MetricSeries], settings: ObserveSettings,
                     specs: list[ExclusionSpec]) -> tuple[Optional[float], list[str]]:
    """Error rate from the edge counters with the enabled exclusions applied. None when the counters are absent."""
    edge = [m for m in metrics if m.name in (EDGE_TOTAL, EDGE_ERRORS)
            and (settings.measured_at is None or m.labels.get("source") == settings.measured_at)
            and m.labels.get("service", settings.service) == settings.service]
    totals = [m for m in edge if m.name == EDGE_TOTAL]
    errors = [m for m in edge if m.name == EDGE_ERRORS]
    if not totals or not errors:
        return None, ["no edge request counters in the metric series"]
    notes: list[str] = []
    for spec in specs:
        if spec.enabled and spec.metric_equivalent() is None and spec.conditions[0].field != "attempt_number":
            notes.append(f"metric path cannot apply exclusion {spec.id!r} (no counter label for it)")
    active = {spec.metric_equivalent() for spec in specs if spec.enabled and spec.metric_equivalent()}

    def split(series: list[MetricSeries], label: str):
        return [m for m in series if label in m.labels], [m for m in series if label not in m.labels]

    # a label used for a split (rollout): use the split series when its rule is on, else the aggregate
    for label, value in [eq for eq in METRIC_EQUIVALENTS.values() if eq and eq[0] == "rollout"]:
        for name in ("totals", "errors"):
            series = totals if name == "totals" else errors
            labelled, plain = split(series, label)
            if not labelled:
                continue
            if (label, value) in active:
                chosen = [m for m in labelled if m.labels[label] != value]
            else:
                chosen = plain or labelled
            if name == "totals":
                totals = chosen
            else:
                errors = chosen
    total = sum(m.value for m in totals)
    err = sum(m.value for m in errors)
    # a label on the error counter only (status): drop those errors AND those requests when its rule is on
    for label, value in [eq for eq in METRIC_EQUIVALENTS.values() if eq and eq[0] == "status"]:
        if (label, value) in active:
            shed = sum(m.value for m in errors if m.labels.get(label) == value)
            err -= shed
            total -= shed
    if total <= 0:
        return None, notes + ["edge request counters total zero after exclusions"]
    return err / total, notes


# ── extras ────────────────────────────────────────────────────
def _retry_stats(requests: list[RequestObservation], metrics: list[MetricSeries]) -> Optional[RetryStats]:
    rq_total = sum(m.value for m in metrics if m.name == RQ_TOTAL)
    rq_retry = sum(m.value for m in metrics if m.name == RQ_RETRY)
    if not any(m.name == RQ_TOTAL for m in metrics) or not any(m.name == RQ_RETRY for m in metrics) or not requests:
        return None
    attempts = len(requests)
    failed_attempts = sum(r.outcome == "error" for r in requests)
    failed_first = sum(r.outcome == "error" and r.attempt_number == 1 for r in requests)
    retries = sum(r.attempt_number > 1 for r in requests)
    return RetryStats(
        upstream_rq_total=int(rq_total), upstream_rq_retry=int(rq_retry),
        failed_attempt_rate=failed_attempts / attempts,
        attempts_per_failed_request=(failed_first + retries) / failed_first if failed_first else 0.0,
        load_amplification=rq_total / (rq_total - rq_retry) if rq_total > rq_retry else 0.0)


MESH_COUNTER = "istio_requests_total"
BREAKDOWN_LABELS = ("pod", "route")


def _is_5xx(m: MetricSeries) -> bool:
    return str(m.labels.get("response_code", "")).startswith("5")


def _is_shed(m: MetricSeries) -> bool:
    return str(m.labels.get("response_code")) == "429" or m.labels.get("response_flags") == "RL"


def _same(a: Optional[str], b: Optional[str]) -> bool:
    return bool(a) and bool(b) and str(a).strip().lower() == str(b).strip().lower()


def mesh_counter_path(metrics: Iterable[MetricSeries], settings: ObserveSettings) -> Optional[dict[str, Any]]:
    """User-visible totals for the service from mesh request counters (window increases). None when absent."""
    series = [m for m in metrics if m.name == MESH_COUNTER and not any(k in m.labels for k in BREAKDOWN_LABELS)]
    inbound = [m for m in series if m.labels.get("reporter") == "destination"
               and _same(m.labels.get("destination_service"), settings.service)]
    if not inbound:
        return None
    outbound = [m for m in series if m.labels.get("reporter") in ("source", "waypoint")
                and _same(m.labels.get("source_workload"), settings.service) and _is_5xx(m)]
    raw_total = sum(m.value for m in inbound) + sum(m.value for m in outbound)
    raw_errors = sum(m.value for m in inbound if _is_5xx(m)) + sum(m.value for m in outbound)
    shed = sum(m.value for m in inbound if _is_shed(m))
    return {"raw_total": int(round(raw_total)), "raw_errors": int(round(raw_errors)), "shed": int(round(shed)),
            "series": [m.id for m in inbound + outbound]}


def _observe_from_counters(data: ScenarioData, settings: ObserveSettings, specs: list["ExclusionSpec"],
                           mesh: dict[str, Any]) -> ObserveResult:
    rate_limit_on = any(s.enabled and s.metric_equivalent() == METRIC_EQUIVALENTS["mesh_rejected"] for s in specs)
    shed = mesh["shed"] if rate_limit_on else 0
    raw_total, raw_errors = mesh["raw_total"], mesh["raw_errors"]
    uv_total, uv_errors = raw_total - shed, raw_errors
    uv_rate = 0.0 if uv_total <= 0 else uv_errors / uv_total
    exclusions = []
    for spec in specs:
        if spec.metric_equivalent() == METRIC_EQUIVALENTS["mesh_rejected"]:
            removed = shed if spec.enabled else 0
            exclusions.append(ExclusionResult(
                rule_id=spec.id, enabled=spec.enabled, removed=removed,
                sli_without_rule=_sli(uv_errors, uv_total + removed),
                explain=spec.explain(removed) + " (429 / RL in the mesh counters)" if spec.enabled
                else f"disabled: {spec.id} ({spec.describe()})"))
        else:
            exclusions.append(ExclusionResult(
                rule_id=spec.id, enabled=spec.enabled, removed=0, sli_without_rule=_sli(uv_errors, uv_total),
                explain=f"{spec.id} ({spec.describe()}): not separable in mesh request counters, nothing removed"))
    rps = data.rps or settings.rps
    budget_total = settings.window_days * 86400 * rps * (1 - settings.objective)
    consumed_pct = 0.0 if budget_total <= 0 else uv_errors / budget_total * 100
    fixture_seconds = int((data.window_end - data.window_start).total_seconds())
    burn = compute_burn(errors=uv_errors, total=uv_total, fixture_seconds=fixture_seconds,
                        objective=settings.objective, ladder=list(settings.ladder),
                        assumption=settings.long_window_assumption)
    return ObserveResult(
        raw_total=raw_total, raw_errors=raw_errors, raw_error_rate=0.0 if raw_total == 0 else raw_errors / raw_total,
        exclusions=exclusions, user_visible_total=uv_total, user_visible_errors=uv_errors,
        user_visible_error_rate=uv_rate, sli=_sli(uv_errors, uv_total), objective=settings.objective,
        budget_total=budget_total, budget_consumed=uv_errors, budget_consumed_pct=consumed_pct,
        budget_remaining_pct=100.0 - consumed_pct, burn=burn, metric_path_error_rate=uv_rate,
        path_mismatch_warning=(f"SLI computed from mesh request counters ({MESH_COUNTER}, "
                               f"{len(mesh['series'])} series): this source has no per-request rows"),
        canary_health=None, shed_rate=(shed / raw_total) if shed and raw_total else None,
        retry=_retry_stats([], data.metrics), is_burning=any(t.fires for t in burn.tiers))


def user_visible_requests(data: ScenarioData, settings: ObserveSettings) -> list[RequestObservation]:
    """The requests that count toward the SLI after the enabled exclusions (for blast radius and drill-downs)."""
    specs = [ExclusionSpec.from_config(e) for e in settings.exclusions if e.enabled]
    return [r for r in data.requests if r.service == settings.service and not any(s.matches(r) for s in specs)]


# ── entry point ───────────────────────────────────────────────
def recompute(data: ScenarioData, settings: ObserveSettings) -> ObserveResult:
    """Observe one scenario for one service. Same data + new settings = new answer, no file re-read."""
    specs = [ExclusionSpec.from_config(e) for e in settings.exclusions]
    requests = [r for r in data.requests if r.service == settings.service]
    if not requests:
        mesh = mesh_counter_path(data.metrics, settings)
        if mesh is not None:
            return _observe_from_counters(data, settings, specs, mesh)
    hits = [[s.matches(r) for s in specs] for r in requests]
    configured = [s.enabled for s in specs]

    raw_total, raw_errors = len(requests), sum(r.outcome == "error" for r in requests)
    uv_errors, uv_total, removed = _partition(requests, hits, configured)
    uv_rate = 0.0 if uv_total == 0 else uv_errors / uv_total

    exclusions = []
    for i, spec in enumerate(specs):
        if spec.enabled:
            off = configured.copy()
            off[i] = False
            e_off, t_off, _ = _partition(requests, hits, off)
            exclusions.append(ExclusionResult(rule_id=spec.id, enabled=True, removed=removed[i],
                                              sli_without_rule=_sli(e_off, t_off), explain=spec.explain(removed[i])))
        else:
            would = sum(row[i] for row in hits)
            exclusions.append(ExclusionResult(rule_id=spec.id, enabled=False, removed=0,
                                              sli_without_rule=_sli(uv_errors, uv_total),
                                              explain=f"disabled: {spec.id} ({spec.describe()}) would match "
                                                      f"{would:,} requests"))

    rps = data.rps or settings.rps
    budget_total = settings.window_days * 86400 * rps * (1 - settings.objective)
    consumed_pct = 0.0 if budget_total <= 0 else uv_errors / budget_total * 100
    fixture_seconds = int((data.window_end - data.window_start).total_seconds())
    burn = compute_burn(errors=uv_errors, total=uv_total, fixture_seconds=fixture_seconds,
                        objective=settings.objective, ladder=list(settings.ladder),
                        assumption=settings.long_window_assumption)

    metric_rate, notes = metric_path_rate(data.metrics, settings, specs)
    warnings = []
    if not requests:
        warnings.append(f"no request observations for {settings.service}; the SLI could not be computed from requests")
    if metric_rate is not None and requests and abs(metric_rate - uv_rate) * 100 > PATH_MISMATCH_PP:
        warnings.append(f"request path {uv_rate:.2%} and metric path {metric_rate:.2%} differ by more than "
                        f"{PATH_MISMATCH_PP} percentage points")
    if metric_rate is not None:
        warnings += [n for n in notes if n.startswith("metric path cannot")]

    canary = [r for r in requests if r.is_canary]
    shed = sum(r.mesh_rejected for r in requests)
    return ObserveResult(
        raw_total=raw_total, raw_errors=raw_errors, raw_error_rate=0.0 if raw_total == 0 else raw_errors / raw_total,
        exclusions=exclusions, user_visible_total=uv_total, user_visible_errors=uv_errors,
        user_visible_error_rate=uv_rate, sli=_sli(uv_errors, uv_total), objective=settings.objective,
        budget_total=budget_total, budget_consumed=uv_errors, budget_consumed_pct=consumed_pct,
        budget_remaining_pct=100.0 - consumed_pct, burn=burn, metric_path_error_rate=metric_rate,
        path_mismatch_warning="; ".join(warnings) or None,
        canary_health=(sum(r.outcome == "error" for r in canary) / len(canary)) if canary else None,
        shed_rate=(shed / raw_total) if shed and raw_total else None,
        retry=_retry_stats(requests, data.metrics),
        is_burning=any(t.fires for t in burn.tiers))

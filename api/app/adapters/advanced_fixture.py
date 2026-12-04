"""Advanced fixture adapter (TECHSPEC.md §4.2). Implements TelemetrySource and ChangeSource.

Reads fixtures/advanced/scenario-X.json (Q in the plan; any advanced scenario or variant has the same shape)
and translates it at the boundary into the same ScenarioData the Part I adapter returns:

  * counters  -> MetricSeries over the incident window: the last `window_minutes` of the 72 h file, i.e. the
                 last window_minutes + 1 points (point i sits at window.start + i * step_seconds).
                 Value = increase over the window: last - first scraped value, skipping null (scrape gap);
                 a drop (counter reset) counts the new value instead of going negative. Gauges: last value.
                 Gaps and resets inside the window are listed in context["counter_window"].
  * OTLP spans/logs -> TraceSpan / LogLine; http.status_code becomes http.response.status_code.
  * change_events with source git and a field, on a path inside the repository layout
                 -> ConfigRevision (object_kind from the folder, object_name = file stem).
                 Everything else (gitops, k8s_audit, feature_flag, and git events with no field or an unknown
                 path) -> ChangeEvent for display; context["sources_searched"] lists all sources.
  * requests is empty: advanced files carry counters, not per-request rows.
  * decision_time = context.decision_time if present, else the file's window end.

Unknown names are kept as recorded and listed in context["load_warnings"]; nothing is mapped or guessed.
The returned ScenarioData is shared through a per-file cache: treat it as read-only.
"""
from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path
from typing import Any, Optional

from pydantic import ValidationError

from app.adapters.fixture_common import (
    FileCache, FixtureError, author_type, check_counts, check_unique_ids, controller_names, nanos_to_utc,
    read_json, to_utc, unknown_names, warning,
)
from app.adapters.fixture_telemetry import normalise_span_attributes
from app.domain.models import ChangeEvent, ConfigRevision, LogLine, MetricSeries, ScenarioData, TraceSpan
from app.ports import ScenarioListing, ScenarioNotFound

REQUIRED_KEYS = ("scenario", "title", "window", "context", "counters", "otlp", "change_events")
KNOWN_SOURCES = ("git", "gitops", "k8s_audit", "feature_flag")
SPAN_KINDS = {1: "INTERNAL", 2: "SERVER", 3: "CLIENT"}          # SCHEMA allows only these three
STATUS_CODES = {0: "UNSET", 1: "OK", 2: "ERROR"}

# Which object kind each folder of a configuration repository holds. A format translation table for the
# fixtures' Git paths; a path outside it gets no ConfigRevision (it is kept as a ChangeEvent), never a guess.
DEFAULT_REPOSITORY_LAYOUT: dict[str, dict[str, str]] = {
    "infra/mesh": {"destinationrules": "DestinationRule", "virtualservices": "VirtualService",
                   "envoyfilters": "EnvoyFilter", "peerauthentications": "PeerAuthentication"},
    "infra/services": {"deployments": "Deployment", "services": "Service", "rollouts": "Rollout",
                       "configmaps": "ConfigMap"},
}


class AdvancedFixture:
    """TelemetrySource + ChangeSource over fixtures/advanced/ (and advanced/variants/).

    fixtures_dir        the fixtures folder (the one holding advanced/)
    rps                 slo.yaml -> rps (advanced files state no request rate)
    window_minutes      incident window length, ending at the file's window end
    service_directory   {"services": [...], "edge_path": [...]}; advanced files carry none. If omitted, it is
                        taken from the first Part I fixture found in fixtures_dir, and that is recorded.
    emergency_pattern   slo.yaml -> safety.emergency_pattern, used for is_emergency when a commit does not record it
    bot_authors_pattern slo.yaml -> safety.bot_authors_pattern
    """

    def __init__(self, fixtures_dir: str | Path, rps: int, window_minutes: int = 5,
                 service_directory: Optional[dict[str, Any]] = None, emergency_pattern: str = "^EMERGENCY-",
                 bot_authors_pattern: Optional[str] = None,
                 repository_layout: Optional[dict[str, dict[str, str]]] = None, cache: Optional[FileCache] = None):
        if window_minutes < 1:
            raise ValueError("window_minutes must be at least 1")
        self.root = Path(fixtures_dir)
        self.rps, self.window_minutes = int(rps), int(window_minutes)
        self.emergency = re.compile(emergency_pattern)
        self.bot_pattern = re.compile(bot_authors_pattern) if bot_authors_pattern else None
        self.layout = repository_layout or DEFAULT_REPOSITORY_LAYOUT
        self._directory = service_directory
        self._cache = cache or FileCache()

    # ---------------------------------------------------------------- ports
    def load(self, scenario_id: str) -> ScenarioData:
        path = self._path(scenario_id)
        return self._cache.get(path, (self.window_minutes, self.rps), lambda: self._parse(path))

    def changes(self, scenario_id: str) -> list[ConfigRevision]:
        return list(self.load(scenario_id).revisions)

    def scenarios(self) -> list[ScenarioListing]:
        adv = self.root / "advanced"
        files = sorted(adv.glob("scenario-*.json")) + sorted((adv / "variants").glob("*.json"))
        out = []
        for path in files:
            sid = path.stem[len("scenario-"):] if path.stem.startswith("scenario-") else path.stem
            out.append(ScenarioListing(sid, str(read_json(path).get("title", sid)), ("corrected",)))
        return out

    # ---------------------------------------------------------------- files
    def _path(self, scenario_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", scenario_id or ""):
            raise ScenarioNotFound(str(scenario_id), "advanced fixtures")
        adv = self.root / "advanced"
        for path in (adv / f"scenario-{scenario_id}.json", adv / "variants" / f"{scenario_id}.json"):
            if path.is_file():
                return path
        raise ScenarioNotFound(scenario_id, f"advanced fixtures at {adv}")

    def _service_directory(self) -> tuple[dict[str, Any], str]:
        if self._directory is not None:
            return self._directory, "configured"
        for path in sorted(self.root.glob("scenario-*.compact.json")):
            ctx = read_json(path).get("context") or {}
            if ctx.get("services"):
                return {"services": ctx["services"], "edge_path": ctx.get("edge_path")}, path.name
        return {"services": [], "edge_path": None}, "none found"

    # ---------------------------------------------------------------- parse
    def _parse(self, path: Path) -> ScenarioData:
        data = read_json(path)
        try:
            return self._build(path, data)
        except FixtureError:
            raise
        except (KeyError, TypeError, ValueError, ValidationError) as exc:
            raise FixtureError(f"{path.name}: malformed record ({type(exc).__name__}: {exc})") from exc

    def _build(self, path: Path, data: dict[str, Any]) -> ScenarioData:
        for key in REQUIRED_KEYS:
            if key not in data:
                raise FixtureError(f"{path.name}: missing top-level key {key!r}")
        window, ctx = data["window"], dict(data["context"] or {})
        full_start, full_end = to_utc(window["start"], "window.start"), to_utc(window["end"], "window.end")
        step, points = int(window["step_seconds"]), int(window["points"])
        decision = to_utc(ctx.get("decision_time"), "context.decision_time") or full_end
        warnings: list[dict] = []

        metrics, counter_report = self._metrics(path, data["counters"], full_start, step, points)
        spans = self._spans(data["otlp"].get("traces") or {})
        logs = self._logs(data["otlp"].get("logs") or {})
        directory, directory_source = self._service_directory()
        principals = ctx.get("human_principals") or []
        revisions, events = [], []
        for n, e in enumerate(data["change_events"], start=1):
            rev = self._revision(n, e, principals)
            if rev is not None:
                revisions.append(rev)
            else:
                events.append(self._event(n, e, warnings))

        check_counts(path, {"counter_series": len(data["counters"]), "points_per_series": points,
                            "otlp_spans": len(spans), "otlp_logs": len(logs),
                            "change_events": len(data["change_events"]),
                            "change_sources": sorted({e.get("source") for e in data["change_events"]})}, warnings)
        for kind, records in (("span", spans), ("log", logs), ("metric", metrics)):
            check_unique_ids(path, kind, [r.id for r in records])

        known = {s["id"] for s in directory.get("services", []) if isinstance(s, dict) and "id" in s}
        if not known:
            warnings.append(warning("no_service_directory", "scenario", str(data["scenario"]),
                                    "no service directory available; unknown-service check skipped"))
        else:
            names: list[tuple[str, str, Optional[str]]] = []
            names += [("span", s.id, s.service) for s in spans]
            names += [("log", l.id, l.service) for l in logs]
            names += [("metric", m.id, m.labels.get(k)) for m in metrics
                      for k in ("destination_service", "source_workload")]
            warnings += unknown_names(known, controller_names(ctx), names)

        # The window is the span of the points actually used (point i sits at start + i * step, so the last
        # point of a file ending 02:05 is 02:04). decision_time stays the file's end unless the context says otherwise.
        window_start, window_end = to_utc(counter_report["start"]), to_utc(counter_report["end"])
        ctx.update(
            part="advanced", fixture_file=str(path), load_warnings=warnings, notes=list(data.get("notes") or []),
            services=directory.get("services", []), edge_path=directory.get("edge_path"),
            service_directory_source=directory_source,
            full_window={"start": full_start.isoformat(), "end": full_end.isoformat(), "step_seconds": step,
                         "points": points},
            counter_window=counter_report,
            sources_searched=sorted({str(e.get("source")) for e in data["change_events"]}),
        )
        return ScenarioData(
            scenario_id=str(data["scenario"]), title=str(data["title"]), reading="corrected",
            window_start=window_start, window_end=window_end, rps=self.rps, decision_time=decision, context=ctx,
            requests=[], metrics=metrics, logs=logs, spans=spans, revisions=revisions, change_events=events)

    # ---------------------------------------------------------------- counters
    def _metrics(self, path: Path, counters: list[dict], start, step: int, points: int):
        n_points = self.window_minutes * 60 // step + 1           # e.g. 6 points at 60 s = a 5-minute increase
        if n_points > points:
            raise FixtureError(f"{path.name}: window of {self.window_minutes} min needs {n_points} points, "
                               f"file has {points}")
        first_idx = points - n_points
        w_start = start + timedelta(seconds=first_idx * step)
        w_end = start + timedelta(seconds=(points - 1) * step)
        metrics, report = [], {"method": "increase over the window; null skipped; reset counts the new value",
                               "first_point": first_idx, "last_point": points - 1,
                               "start": w_start.isoformat(), "end": w_end.isoformat(), "gaps": [], "resets": []}
        for n, c in enumerate(counters, start=1):
            values = c.get("values", [])
            if len(values) != points:
                raise FixtureError(f"{path.name}: counter {n} ({c.get('name')}) has {len(values)} points, "
                                   f"expected {points}")
            sid = f"CTR-{n:02d}"
            window_vals = values[first_idx:]
            scraped = [(first_idx + i, float(v)) for i, v in enumerate(window_vals) if v is not None]
            gap_idx = [first_idx + i for i, v in enumerate(window_vals) if v is None]
            if gap_idx:
                report["gaps"].append({"series": sid, "points": gap_idx})
            if not scraped:
                report["gaps"].append({"series": sid, "points": "all", "note": "no data in the window; omitted"})
                continue
            if c.get("type") == "gauge":
                value = scraped[-1][1]
            else:
                value, prev = 0.0, scraped[0][1]
                for idx, v in scraped[1:]:
                    if v < prev:
                        report["resets"].append({"series": sid, "point": idx})
                        value += v
                    else:
                        value += v - prev
                    prev = v
            metrics.append(MetricSeries(id=sid, name=c["name"],
                                        labels={str(k): str(v) for k, v in (c.get("labels") or {}).items()},
                                        window_start=w_start, window_end=w_end, value=value))
        return metrics, report

    # ---------------------------------------------------------------- OTLP
    @staticmethod
    def _spans(traces: dict[str, Any]) -> list[TraceSpan]:
        out, n = [], 0
        for rs in traces.get("resourceSpans", []):
            service = _resource_service(rs.get("resource", {}))
            for ss in rs.get("scopeSpans", []):
                for s in ss.get("spans", []):
                    n += 1
                    kind = SPAN_KINDS.get(int(s.get("kind", 0)))
                    if kind is None:
                        raise FixtureError(f"span {n} has kind {s.get('kind')!r}, outside SERVER/CLIENT/INTERNAL")
                    attrs = normalise_span_attributes(_attrs(s.get("attributes", [])))
                    start = nanos_to_utc(s.get("startTimeUnixNano"))
                    if start is not None:
                        attrs.setdefault("start_time", start.isoformat())
                    out.append(TraceSpan(
                        id=f"SPN-{n:04d}", trace_id=s.get("traceId", ""), span_id=s.get("spanId", ""),
                        parent_span_id=s.get("parentSpanId") or None, service=service, span_kind=kind,
                        status_code=STATUS_CODES.get(int((s.get("status") or {}).get("code", 0)), "UNSET"),
                        attributes=attrs))
        return out

    @staticmethod
    def _logs(logs: dict[str, Any]) -> list[LogLine]:
        out, n = [], 0
        for rl in logs.get("resourceLogs", []):
            service = _resource_service(rl.get("resource", {}))
            for sl in rl.get("scopeLogs", []):
                for lr in sl.get("logRecords", []):
                    n += 1
                    ts = nanos_to_utc(lr.get("timeUnixNano"))
                    if ts is None:
                        raise FixtureError(f"log record {n} has no timeUnixNano")
                    body = lr.get("body") or {}
                    attrs = _attrs(lr.get("attributes", []))
                    out.append(LogLine(
                        id=f"LOG-{n:04d}", timestamp=ts, service=service,
                        level=str(lr.get("severityText") or "UNSET"),
                        message=body["stringValue"] if "stringValue" in body else str(_value(body)),
                        trace_id=lr.get("traceId") or None, response_flags=attrs.get("response_flags"),
                        upstream_cluster=attrs.get("upstream_cluster"),
                        request_id=attrs.get("x-request-id") or attrs.get("request_id"),
                        reporter=attrs.get("reporter")))
        return out

    # ---------------------------------------------------------------- change events
    def _object(self, repo: Optional[str], path: Optional[str]) -> tuple[Optional[str], Optional[str]]:
        if not repo or not path or "/" not in path:
            return None, None
        folder, filename = path.rsplit("/", 1)
        kind = (self.layout.get(repo) or {}).get(folder)
        if kind is None or not filename.endswith((".yaml", ".yml")):
            return None, None
        return kind, filename.rsplit(".", 1)[0]

    def _revision(self, n: int, e: dict[str, Any], principals) -> Optional[ConfigRevision]:
        if e.get("source") != "git" or not e.get("field") or not e.get("sha") or not e.get("author"):
            return None
        kind, name = self._object(e.get("repo"), e.get("path"))
        if kind is None:
            return None
        message = e.get("message") or ""          # untrusted text: stored verbatim, never acted on
        recorded = e.get("is_emergency")
        return ConfigRevision(
            id=f"CHG-{n:03d}", repository=e["repo"], path=e["path"], object_kind=kind, object_name=name,
            field=e["field"], previous_value="" if e.get("previous") is None else str(e["previous"]),
            current_value="" if e.get("current") is None else str(e["current"]), commit_sha=e["sha"],
            author=e["author"], committed_at=to_utc(e["at"], "change_events.at"), message=message,
            is_emergency=bool(recorded) if recorded is not None else bool(self.emergency.search(message)),
            merged_at=to_utc(e.get("merged_at")), synced_at=to_utc(e.get("synced_at")),
            author_type=author_type(e["author"], self.bot_pattern, principals))

    def _event(self, n: int, e: dict[str, Any], warnings: list[dict]) -> ChangeEvent:
        src = e.get("source")
        if src not in KNOWN_SOURCES:
            raise FixtureError(f"change event {n} has unknown source {src!r}")
        if src == "git":
            warnings.append(warning("git_change_without_object", "change_event", f"CHG-{n:03d}",
                                    f"git change on {e.get('path')!r} in {e.get('repo')!r} has no field or a path "
                                    "outside the repository layout; kept as a change event, no object named"))
        return ChangeEvent(id=f"CHG-{n:03d}", source=src, at=to_utc(e["at"], "change_events.at"),
                           summary=_summary(e), raw=dict(e))


def _summary(e: dict[str, Any]) -> str:
    src = e.get("source")
    if src == "git":
        return (f"git {e.get('sha')} by {e.get('author')}: {e.get('path')} {e.get('field') or ''} "
                f"{e.get('previous', '')} -> {e.get('current', '')}").strip()
    if src == "gitops":
        target = e.get("app") or e.get("name")
        return (f"{e.get('controller')} {e.get('event')} {target} rev {e.get('revision')}: {e.get('result')}"
                f" ({e.get('initiated_by') or e.get('reason') or 'no initiator recorded'})")
    if src == "k8s_audit":
        change = f" {e.get('field')}: {e.get('previous')} -> {e.get('value')}" if e.get("field") else ""
        return f"k8s {e.get('verb')} {e.get('resource')} by {e.get('user')}{change}"
    return f"flag {e.get('flag')}: {e.get('previous')} -> {e.get('current')} by {e.get('actor')}"


def _value(v: dict[str, Any]) -> Any:
    """OTLP AnyValue -> plain Python value."""
    for key, conv in (("stringValue", str), ("intValue", int), ("doubleValue", float), ("boolValue", bool)):
        if key in v:
            return conv(v[key])
    if "arrayValue" in v:
        return [_value(x) for x in v["arrayValue"].get("values", [])]
    if "kvlistValue" in v:
        return _attrs(v["kvlistValue"].get("values", []))
    return None


def _attrs(items: list) -> dict[str, Any]:
    return {a["key"]: _value(a.get("value", {})) for a in items or []}


def _resource_service(resource: dict[str, Any]) -> str:
    name = _attrs(resource.get("attributes", [])).get("service.name")
    if not name:
        raise FixtureError("an OTLP resource has no service.name")
    return str(name)

"""Fixture telemetry adapter for Part I scenarios (TECHSPEC.md §4.1). Implements TelemetrySource and ChangeSource.

Reads fixtures/scenario-X.compact.json (reading "original") or fixtures/corrected/scenario-X.compact.json
(reading "corrected", the default) and returns ScenarioData (SCHEMA.md §1):

  * compact request rows expanded: id = REQ-{n:05d} (1-based), timestamp = window.start + offset seconds
  * every timestamp converted to aware UTC (display in UTC+6 is the UI's job)
  * decision_time = context.decision_time if present, else window.end (TECHSPEC §4.3: never the wall clock)
  * author_type derived per SCHEMA §6
  * checks: required keys and columns, known outcomes, attempt_number >= 1, unique IDs, counts against
    index.json. A failed check raises FixtureError and returns nothing (fail closed).
  * unknown service names are kept exactly as recorded and listed in context["load_warnings"], never mapped.

Scenario ids are discovered from the files present; no scenario letter is hard-coded.
Request rows are re-read from the file (TECHSPEC §15), with a per-file-version cache.
The returned ScenarioData is shared through that cache: treat it as read-only.
"""
from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path
from typing import Any, Iterable, Optional

from pydantic import ValidationError

from app.adapters.fixture_common import (
    FileCache, FixtureError, author_type, check_counts, check_unique_ids, controller_names, read_json, to_utc,
    unknown_names,
)
from app.domain.models import (
    ConfigRevision, LogLine, MetricSeries, RequestObservation, ScenarioData, TraceSpan,
)
from app.ports import ScenarioListing, ScenarioNotFound

READINGS = ("original", "corrected")
REQUIRED_KEYS = ("scenario", "title", "window", "context", "request_observations")
REQUIRED_COLUMNS = ("timestamp", "route", "service", "outcome", "attempt_number",
                    "is_canary", "mesh_rejected", "latency_ms")
KNOWN_OUTCOMES = {"success", "error"}


class FixtureTelemetry:
    """TelemetrySource + ChangeSource over the Part I fixtures.

    fixtures_dir   folder holding scenario-*.compact.json and corrected/ (point it at a reseeded folder to reseed)
    reading        "original" | "corrected"  (slo.yaml -> reading)
    bot_authors_pattern  regex from slo.yaml -> safety.bot_authors_pattern
    """

    def __init__(self, fixtures_dir: str | Path, reading: str = "corrected",
                 bot_authors_pattern: Optional[str] = None, cache: Optional[FileCache] = None):
        if reading not in READINGS:
            raise ValueError(f"reading must be one of {READINGS}, got {reading!r}")
        self.root = Path(fixtures_dir)
        self.reading = reading
        self.bot_pattern = re.compile(bot_authors_pattern) if bot_authors_pattern else None
        self._cache = cache or FileCache()

    # ---------------------------------------------------------------- ports
    def load(self, scenario_id: str) -> ScenarioData:
        path = self._path(scenario_id, self.reading)
        return self._cache.get(path, (self.reading, self.bot_pattern.pattern if self.bot_pattern else None),
                               lambda: self._parse(path))

    def changes(self, scenario_id: str) -> list[ConfigRevision]:
        return list(self.load(scenario_id).revisions)

    def scenarios(self) -> list[ScenarioListing]:
        found: dict[str, dict[str, Any]] = {}
        for reading in READINGS:
            for path in sorted(self._folder(reading).glob("scenario-*.compact.json")):
                sid = path.name[len("scenario-"):-len(".compact.json")]
                row = found.setdefault(sid, {"title": None, "readings": []})
                row["readings"].append(reading)
                if row["title"] is None:
                    row["title"] = str(read_json(path).get("title", sid))
        return [ScenarioListing(sid, row["title"], tuple(row["readings"])) for sid, row in sorted(found.items())]

    # ---------------------------------------------------------------- files
    def _folder(self, reading: str) -> Path:
        return self.root / "corrected" if reading == "corrected" else self.root

    def _path(self, scenario_id: str, reading: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", scenario_id or ""):
            raise ScenarioNotFound(str(scenario_id), f"{reading} fixtures")
        path = self._folder(reading) / f"scenario-{scenario_id}.compact.json"
        if not path.is_file():
            raise ScenarioNotFound(scenario_id, f"{reading} fixtures at {self._folder(reading)}")
        return path

    # ---------------------------------------------------------------- parse
    def _parse(self, path: Path) -> ScenarioData:
        data = read_json(path)
        try:
            return self._build(path, data)
        except FixtureError:
            raise
        except (KeyError, TypeError, ValueError, ValidationError) as exc:      # malformed record: fail closed
            raise FixtureError(f"{path.name}: malformed record ({type(exc).__name__}: {exc})") from exc

    def _build(self, path: Path, data: dict[str, Any]) -> ScenarioData:
        for key in REQUIRED_KEYS:
            if key not in data:
                raise FixtureError(f"{path.name}: missing top-level key {key!r}")
        window, ctx = data["window"], dict(data["context"])
        start, end = to_utc(window["start"], "window.start"), to_utc(window["end"], "window.end")
        decision = to_utc(ctx.get("decision_time"), "context.decision_time") or end
        warnings: list[dict] = []

        requests = self._requests(path, data["request_observations"], start)
        metrics = [MetricSeries(id=m["id"], name=m["name"],
                                labels={str(k): str(v) for k, v in (m.get("labels") or {}).items()},
                                window_start=to_utc(m.get("window_start") or window["start"]),
                                window_end=to_utc(m.get("window_end") or window["end"]), value=float(m["value"]))
                   for m in data.get("metric_series", [])]
        logs = [LogLine(id=l["id"], timestamp=to_utc(l["timestamp"]), service=l["service"],
                        level=str(l.get("level") or "UNSET"), message=l.get("message", ""),
                        trace_id=l.get("trace_id"), response_flags=l.get("response_flags"),
                        upstream_cluster=l.get("upstream_cluster"), request_id=l.get("request_id"),
                        reporter=l.get("reporter"))
                for l in data.get("log_lines", [])]
        spans = [TraceSpan(id=s["id"], trace_id=s["trace_id"], span_id=s["span_id"],
                           parent_span_id=s.get("parent_span_id"), service=s["service"], span_kind=s["span_kind"],
                           status_code=s["status_code"], attributes=normalise_span_attributes(s.get("attributes")))
                 for s in data.get("trace_spans", [])]
        principals = ctx.get("human_principals") or []
        revisions = [self._revision(c, principals) for c in data.get("config_revisions", [])]

        check_counts(path, {"request_observations": len(requests), "metric_series": len(metrics),
                            "log_lines": len(logs), "trace_spans": len(spans),
                            "config_revisions": len(revisions)}, warnings)
        for kind, records in (("request", requests), ("metric", metrics), ("log", logs), ("span", spans),
                              ("revision", revisions)):
            check_unique_ids(path, kind, [r.id for r in records])

        known = {s["id"] for s in ctx.get("services", []) if isinstance(s, dict) and "id" in s}
        names: list[tuple[str, str, Optional[str]]] = []
        names += [("request", r.id, r.service) for r in requests]
        names += [("log", l.id, l.service) for l in logs]
        names += [("span", s.id, s.service) for s in spans]
        names += [("metric", m.id, m.labels.get("service")) for m in metrics]
        warnings += unknown_names(known, controller_names(ctx), names)

        notes = data.get("corrections") if self.reading == "corrected" else data.get("errata")
        ctx.update(
            part="part1", fixture_file=str(path), load_warnings=warnings,
            notes=[notes] if isinstance(notes, str) else list(notes or []),
            sources_searched=["git"],
        )
        return ScenarioData(
            scenario_id=str(data["scenario"]), title=str(data["title"]), reading=self.reading,
            window_start=start, window_end=end, rps=int(window.get("requests_per_second") or 0),
            decision_time=decision, context=ctx, requests=requests, metrics=metrics, logs=logs, spans=spans,
            revisions=revisions, change_events=[])

    @staticmethod
    def _requests(path: Path, block: dict[str, Any], start) -> list[RequestObservation]:
        columns = block.get("columns", [])
        missing = [c for c in REQUIRED_COLUMNS if c not in columns]
        if missing:
            raise FixtureError(f"{path.name}: request_observations is missing columns {missing}")
        ix = {c: columns.index(c) for c in REQUIRED_COLUMNS}
        out = []
        for n, row in enumerate(block.get("rows", []), start=1):
            if len(row) != len(columns):
                raise FixtureError(f"{path.name}: request row {n} has {len(row)} values for {len(columns)} columns")
            outcome, attempt = row[ix["outcome"]], int(row[ix["attempt_number"]])
            if outcome not in KNOWN_OUTCOMES:
                raise FixtureError(f"{path.name}: request row {n} has unknown outcome {outcome!r}")
            if attempt < 1:
                raise FixtureError(f"{path.name}: request row {n} has attempt_number {attempt}")
            out.append(RequestObservation(
                id=f"REQ-{n:05d}", timestamp=start + timedelta(seconds=row[ix["timestamp"]]),
                route=row[ix["route"]], service=row[ix["service"]], outcome=outcome, attempt_number=attempt,
                is_canary=bool(row[ix["is_canary"]]), mesh_rejected=bool(row[ix["mesh_rejected"]]),
                latency_ms=int(row[ix["latency_ms"]])))
        return out

    def _revision(self, c: dict[str, Any], principals: Iterable[str]) -> ConfigRevision:
        return ConfigRevision(
            id=c["id"], repository=c["repository"], path=c["path"], object_kind=c["object_kind"],
            object_name=c["object_name"], field=c["field"], previous_value=_text(c["previous_value"]),
            current_value=_text(c["current_value"]), commit_sha=c["commit_sha"], author=c["author"],
            committed_at=to_utc(c["committed_at"], "committed_at"), message=c.get("message", ""),
            is_emergency=bool(c.get("is_emergency", False)), merged_at=to_utc(c.get("merged_at")),
            synced_at=to_utc(c.get("synced_at")), author_type=author_type(c["author"], self.bot_pattern, principals))


def normalise_span_attributes(attrs: Optional[dict[str, Any]]) -> dict[str, Any]:
    """TECHSPEC §4.2: http.status_code becomes http.response.status_code (one name for the domain)."""
    out = dict(attrs or {})
    if "http.status_code" in out:
        legacy = out.pop("http.status_code")
        out.setdefault("http.response.status_code", legacy)
    return out


def _text(v: Any) -> str:
    return "" if v is None else str(v)

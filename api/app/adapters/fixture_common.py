"""Helpers shared by fixture_telemetry (A-H) and advanced_fixture (Q).

The anti-corruption layer for organiser fixtures: UTC conversion, index.json count checks, author_type
(SCHEMA.md §6), unknown-identifier warnings, and a small cache so a scenario is parsed once per file version.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from app.ports import TelemetryUnavailable

PLATFORM_ACTORS = ("cha-bagan-ops",)          # this platform's own identity in fixture logs (scenario G)
EMAIL = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")


class FixtureError(TelemetryUnavailable):
    """A fixture failed a check. Nothing from that file is returned."""


def to_utc(value: Optional[str], what: str = "timestamp") -> Optional[datetime]:
    """'2026-12-03T02:00:00+06:00' -> aware UTC datetime. Naive timestamps are refused, never guessed."""
    if value is None:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise FixtureError(f"{what} is not ISO 8601: {value!r}") from exc
    if dt.tzinfo is None:
        raise FixtureError(f"{what} has no UTC offset: {value!r}")
    return dt.astimezone(timezone.utc)


def nanos_to_utc(nanos: Any) -> Optional[datetime]:
    """OTLP times are nanoseconds since the epoch, sent as strings."""
    if nanos in (None, "", 0, "0"):
        return None
    n = int(nanos)
    return datetime.fromtimestamp(n // 1_000_000_000, tz=timezone.utc).replace(microsecond=(n % 1_000_000_000) // 1000)


def author_type(author: Optional[str], bot_pattern: Optional[re.Pattern], human_principals: Iterable[str]) -> str:
    """SCHEMA.md §6: bot if it matches bot_authors_pattern; human if an email or a declared human principal;
    else unknown (the safety chain treats unknown as human)."""
    if not author:
        return "unknown"
    if bot_pattern is not None and bot_pattern.search(author):
        return "bot"
    if author in set(human_principals or ()) or EMAIL.match(author):
        return "human"
    return "unknown"


def index_entry(path: Path) -> Optional[dict[str, Any]]:
    """The entry for this file in the nearest index.json (same folder, or the parent for variants/)."""
    for folder in (path.parent, path.parent.parent):
        index = folder / "index.json"
        if not index.exists():
            continue
        data = json.loads(index.read_text(encoding="utf-8"))
        rel = path.relative_to(folder).as_posix()
        for entry in list(data.get("scenarios", [])) + list(data.get("variants", [])):
            if entry.get("file") == rel:
                return entry
    return None


def check_counts(path: Path, actual: dict[str, Any], warnings: list[dict]) -> None:
    """Compare record counts with index.json. A mismatch fails the file; a missing count is stated, not hidden."""
    entry = index_entry(path)
    expected = (entry or {}).get("counts")
    if not expected:
        warnings.append(warning(
            "index_without_counts" if entry else "no_index_entry", "scenario", path.name,
            f"{path.name}: index.json gives no record counts; counts were not checked"))
        return
    diff = {k: (expected[k], actual[k]) for k in expected if k in actual and expected[k] != actual[k]}
    if diff:
        raise FixtureError(f"{path.name}: record counts differ from index.json (expected, actual): {diff}")


def check_unique_ids(path: Path, kind: str, ids: list[str]) -> None:
    if len(ids) != len(set(ids)):
        raise FixtureError(f"{path.name}: duplicate {kind} IDs")


def warning(kind: str, record_type: str, record_id: str, detail: str, severity: str = "warning") -> dict:
    return {"severity": severity, "kind": kind, "record_type": record_type, "record_id": record_id, "detail": detail}


def unknown_names(known: set[str], controllers: Iterable[str],
                  seen: Iterable[tuple[str, str, Optional[str]]]) -> list[dict]:
    """Flag every service name not in the directory. Names are kept exactly as recorded, never mapped."""
    controllers = [c for c in controllers if c]
    out, done = [], set()
    for record_type, record_id, name in seen:
        if not name or name in known or (record_type, name) in done:
            continue
        done.add((record_type, name))
        if any(name == p or name.startswith(p + "-") for p in PLATFORM_ACTORS):
            out.append(warning("platform_actor", record_type, record_id,
                               f"{name!r} is this platform, not a monitored service; kept as-is", "info"))
        elif any(name.startswith(c) for c in controllers):
            out.append(warning("controller_actor", record_type, record_id,
                               f"{name!r} matches a declared controller; kept as-is", "info"))
        else:
            out.append(warning("unknown_service", record_type, record_id,
                               f"{name!r} is not in the service directory; kept as-is, not mapped"))
    return out


def controller_names(context: dict[str, Any]) -> list[str]:
    return [c.get("name", "") for c in context.get("controllers", []) if isinstance(c, dict)]


def read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_bytes())
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise FixtureError(f"{path.name}: cannot read fixture ({exc})") from exc
    if not isinstance(data, dict):
        raise FixtureError(f"{path.name}: not a fixture object")
    return data


class FileCache:
    """Parse a file once per version (path, size, mtime). Request rows stay out of the database (TECHSPEC §15),
    so this keeps repeated loads cheap while still picking up a reseed or an edited file."""

    def __init__(self, max_entries: int = 32):
        self.max_entries = max_entries
        self._items: dict[tuple, Any] = {}

    def get(self, path: Path, extra_key: tuple, build: Callable[[], Any]) -> Any:
        st = path.stat()
        key = (str(path.resolve()), st.st_size, st.st_mtime_ns, *extra_key)
        if key not in self._items:
            if len(self._items) >= self.max_entries:
                self._items.pop(next(iter(self._items)))
            self._items[key] = build()
        return self._items[key]

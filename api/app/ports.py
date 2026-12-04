"""Ports (TECHSPEC.md §3). typing.Protocol only; adapters implement them, the domain depends on them.

This file holds the ports the fixture loader needs: TelemetrySource, ChangeSource and Clock.
TODO(A0): add Reasoning, Remediation and Store from TECHSPEC.md §3.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.domain.models import ConfigRevision, ScenarioData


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

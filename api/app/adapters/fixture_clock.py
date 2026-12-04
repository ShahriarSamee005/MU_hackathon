"""Fixture clock (TECHSPEC.md §4.3). Implements Clock.

now() is the scenario's decision_time (context.decision_time, or the window end), never the wall clock.
With wall-clock time every 3 December commit looks days old and the 30-minute human_recency rule never fires.
"""
from __future__ import annotations

from datetime import datetime

from app.domain.models import ScenarioData


class FixtureClock:
    def __init__(self, scenario: ScenarioData):
        self._now = scenario.decision_time

    def now(self) -> datetime:
        return self._now

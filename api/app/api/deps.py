"""Dependency wiring (TECHSPEC.md §3). Owner: Person A.

Builds the configured adapters once and hands them to the routes: the store (DATABASE_PATH), the telemetry adapters
(slo.yaml reading; fixtures folder, FIXTURES_DIR to point at a reseeded copy), the reasoning adapter (agent.yaml
reasoning.adapter, built lazily by the service through Person B's make_reasoning). Swapping an adapter is a
config change only.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from app.adapters.sqlite_store import SqliteStore
from app.agent.loop import AgentLoop
from app.api.service import IncidentService
from app.config import AppConfig, load_config

REPO_ROOT = Path(__file__).resolve().parents[3]


@dataclass
class Container:
    service: IncidentService
    loop: AgentLoop


def fixtures_dir(value: Optional[str] = None) -> Path:
    raw = value or os.environ.get("FIXTURES_DIR") or "fixtures"
    p = Path(raw)
    return p if p.is_absolute() else REPO_ROOT / p


def build(cfg: Optional[AppConfig] = None, db_path: Optional[str] = None, fixtures: Optional[str] = None,
          reasoning_factory: Optional[Callable[[Any], Any]] = None) -> Container:
    cfg = cfg or load_config()
    store = SqliteStore(db_path)
    service = IncidentService(cfg, store, fixtures_dir(fixtures), reasoning_factory=reasoning_factory)
    return Container(service=service, loop=AgentLoop(service))

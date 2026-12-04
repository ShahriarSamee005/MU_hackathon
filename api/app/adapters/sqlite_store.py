"""Store adapter on SQLite (TECHSPEC.md §15). Implements ports.Store. Owner: Person A.

* Tables exactly as SCHEMA.md §3 (incidents, events, plans, actions, approvals, corrections, trajectory, llm_cache).
* WAL mode; one connection guarded by a lock, so API worker threads and the background pipeline can share it.
* events is append-only: this module has no UPDATE or DELETE on it. Linking never rewrites an observation.
* actions.idempotency_key is UNIQUE: a second insert of the same key is refused by the database itself.
* Timestamps are stored as ISO 8601 UTC text.

The path comes from DATABASE_PATH (relative paths are resolved against the repository root), default
api/data/sardar.db. ping() tells /health whether the database answers; execution fails closed when it does not.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.domain.models import ActionRecord, RemediationPlan, TrajectoryStep
from app.ports import EventRow, IncidentRow

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PATH = "api/data/sardar.db"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS incidents (
  id TEXT PRIMARY KEY,
  scenario_id TEXT NOT NULL,
  reading TEXT NOT NULL,
  status TEXT NOT NULL,
  severity TEXT, severity_reason TEXT,
  autonomy_level TEXT NOT NULL DEFAULT 'L1',
  manual_review INTEGER NOT NULL DEFAULT 0,
  retries_used INTEGER NOT NULL DEFAULT 0,
  snapshot_json TEXT NOT NULL,
  budget_consumed INTEGER, budget_consumed_pct REAL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entity_id TEXT NOT NULL,
  incident_id TEXT,
  event_type TEXT NOT NULL,
  actor TEXT NOT NULL,
  at TEXT NOT NULL,
  note TEXT,
  before_json TEXT, after_json TEXT
);
CREATE TABLE IF NOT EXISTS plans (
  plan_id TEXT PRIMARY KEY, incident_id TEXT NOT NULL,
  status TEXT NOT NULL, plan_json TEXT NOT NULL,
  edited_by TEXT, edit_note TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS actions (
  action_id TEXT NOT NULL, plan_id TEXT NOT NULL, incident_id TEXT NOT NULL,
  idempotency_key TEXT NOT NULL UNIQUE,
  actor TEXT NOT NULL, executed_at TEXT NOT NULL,
  outcome TEXT NOT NULL, before_json TEXT, after_json TEXT, simulated INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  plan_id TEXT NOT NULL, action_id TEXT, decision TEXT NOT NULL,
  actor TEXT NOT NULL, role TEXT NOT NULL, rationale TEXT, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS corrections (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  incident_id TEXT NOT NULL, kind TEXT NOT NULL,
  before_json TEXT, after_json TEXT, actor TEXT NOT NULL, rationale TEXT, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trajectory (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  incident_id TEXT NOT NULL, step INTEGER NOT NULL, step_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS llm_cache (
  input_hash TEXT PRIMARY KEY, adapter TEXT NOT NULL, model TEXT,
  output_raw TEXT NOT NULL, created_at TEXT NOT NULL
);
"""


def database_path(value: Optional[str] = None) -> Path:
    raw = value or os.environ.get("DATABASE_PATH") or DEFAULT_PATH
    p = Path(raw)
    return p if p.is_absolute() else REPO_ROOT / p


def _iso(dt: datetime) -> str:
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()


def _dt(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _j(value: Any) -> Optional[str]:
    return None if value is None else json.dumps(value, ensure_ascii=False, default=str)


def _load(text: Optional[str]) -> Any:
    return None if text is None else json.loads(text)


class SqliteStore:
    def __init__(self, path: Optional[str | Path] = None):
        self.path = database_path(str(path) if path else None)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=5)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.execute("PRAGMA busy_timeout = 5000")
            self._conn.executescript(SCHEMA_SQL)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def ping(self) -> bool:
        try:
            with self._lock:
                self._conn.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False

    def _exec(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, args)
            self._conn.commit()
            return cur

    def _all(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, args).fetchall()

    # ── incidents ─────────────────────────────────────────────
    def next_incident_id(self) -> str:
        with self._lock:
            n = self._conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0]
        return f"INC-{n + 1:04d}"

    def create_incident(self, row: IncidentRow) -> IncidentRow:
        self._exec("INSERT INTO incidents (id, scenario_id, reading, status, severity, severity_reason, "
                   "autonomy_level, manual_review, retries_used, snapshot_json, budget_consumed, "
                   "budget_consumed_pct, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (row.id, row.scenario_id, row.reading, row.status, row.severity, row.severity_reason,
                    row.autonomy_level, int(row.manual_review), row.retries_used, _j(row.snapshot),
                    row.budget_consumed, row.budget_consumed_pct, _iso(row.created_at), _iso(row.updated_at)))
        return row

    def update_incident(self, row: IncidentRow) -> None:
        self._exec("UPDATE incidents SET status=?, severity=?, severity_reason=?, autonomy_level=?, manual_review=?, "
                   "retries_used=?, snapshot_json=?, budget_consumed=?, budget_consumed_pct=?, updated_at=? WHERE id=?",
                   (row.status, row.severity, row.severity_reason, row.autonomy_level, int(row.manual_review),
                    row.retries_used, _j(row.snapshot), row.budget_consumed, row.budget_consumed_pct,
                    _iso(row.updated_at), row.id))

    def get_incident(self, incident_id: str) -> Optional[IncidentRow]:
        rows = self._all("SELECT * FROM incidents WHERE id=?", (incident_id,))
        return self._incident(rows[0]) if rows else None

    def list_incidents(self, status: Optional[str] = None, severity: Optional[str] = None) -> list[IncidentRow]:
        sql, args = "SELECT * FROM incidents WHERE 1=1", []
        if status:
            sql += " AND status=?"
            args.append(status)
        if severity:
            sql += " AND severity=?"
            args.append(severity)
        return [self._incident(r) for r in self._all(sql + " ORDER BY created_at DESC, id DESC", tuple(args))]

    @staticmethod
    def _incident(r: sqlite3.Row) -> IncidentRow:
        return IncidentRow(id=r["id"], scenario_id=r["scenario_id"], reading=r["reading"], status=r["status"],
                           created_at=_dt(r["created_at"]), updated_at=_dt(r["updated_at"]),
                           snapshot=_load(r["snapshot_json"]) or {}, severity=r["severity"],
                           severity_reason=r["severity_reason"], autonomy_level=r["autonomy_level"],
                           manual_review=bool(r["manual_review"]), retries_used=r["retries_used"],
                           budget_consumed=r["budget_consumed"], budget_consumed_pct=r["budget_consumed_pct"])

    # ── events (append-only) ──────────────────────────────────
    def append_event(self, event: EventRow) -> EventRow:
        cur = self._exec("INSERT INTO events (entity_id, incident_id, event_type, actor, at, note, before_json, "
                         "after_json) VALUES (?,?,?,?,?,?,?,?)",
                         (event.entity_id, event.incident_id, event.event_type, event.actor, _iso(event.at),
                          event.note, _j(event.before), _j(event.after)))
        return EventRow(**{**event.__dict__, "id": cur.lastrowid})

    def events(self, entity_id: str) -> list[EventRow]:
        rows = self._all("SELECT * FROM events WHERE entity_id=? OR incident_id=? ORDER BY id", (entity_id, entity_id))
        return [EventRow(entity_id=r["entity_id"], event_type=r["event_type"], actor=r["actor"], at=_dt(r["at"]),
                         incident_id=r["incident_id"], note=r["note"], before=_load(r["before_json"]),
                         after=_load(r["after_json"]), id=r["id"]) for r in rows]

    # ── plans and actions ─────────────────────────────────────
    def save_plan(self, plan: RemediationPlan) -> None:
        self._exec("INSERT INTO plans (plan_id, incident_id, status, plan_json, edited_by, edit_note, created_at) "
                   "VALUES (?,?,?,?,?,?,?) ON CONFLICT(plan_id) DO UPDATE SET status=excluded.status, "
                   "plan_json=excluded.plan_json, edited_by=excluded.edited_by, edit_note=excluded.edit_note",
                   (plan.plan_id, plan.incident_id, plan.status, plan.model_dump_json(), plan.edited_by,
                    plan.edit_note, _iso(datetime.now(timezone.utc))))

    def get_plan(self, plan_id: str) -> Optional[RemediationPlan]:
        rows = self._all("SELECT plan_json FROM plans WHERE plan_id=?", (plan_id,))
        return RemediationPlan.model_validate_json(rows[0]["plan_json"]) if rows else None

    def plans_for(self, incident_id: str) -> list[RemediationPlan]:
        return [RemediationPlan.model_validate_json(r["plan_json"])
                for r in self._all("SELECT plan_json FROM plans WHERE incident_id=? ORDER BY created_at, plan_id",
                                   (incident_id,))]

    def action_by_key(self, idempotency_key: str) -> Optional[ActionRecord]:
        rows = self._all("SELECT * FROM actions WHERE idempotency_key=?", (idempotency_key,))
        return self._action(rows[0]) if rows else None

    def save_action(self, record: ActionRecord) -> None:
        self._exec("INSERT INTO actions (action_id, plan_id, incident_id, idempotency_key, actor, executed_at, "
                   "outcome, before_json, after_json, simulated) VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (record.action_id, record.plan_id, record.incident_id, record.idempotency_key, record.actor,
                    _iso(record.executed_at), record.outcome, _j(record.before), _j(record.after),
                    int(record.simulated)))

    def actions_for(self, incident_id: str) -> list[ActionRecord]:
        return [self._action(r) for r in self._all("SELECT * FROM actions WHERE incident_id=? ORDER BY executed_at",
                                                   (incident_id,))]

    @staticmethod
    def _action(r: sqlite3.Row) -> ActionRecord:
        return ActionRecord(action_id=r["action_id"], plan_id=r["plan_id"], incident_id=r["incident_id"],
                            idempotency_key=r["idempotency_key"], actor=r["actor"],
                            executed_at=_dt(r["executed_at"]), before=_load(r["before_json"]) or {},
                            after=_load(r["after_json"]) or {}, outcome=r["outcome"], simulated=bool(r["simulated"]))

    # ── approvals and corrections ─────────────────────────────
    def save_approval(self, plan_id: str, action_id: Optional[str], decision: str, actor: str, role: str,
                      rationale: Optional[str], at: datetime) -> None:
        self._exec("INSERT INTO approvals (plan_id, action_id, decision, actor, role, rationale, at) "
                   "VALUES (?,?,?,?,?,?,?)", (plan_id, action_id, decision, actor, role, rationale, _iso(at)))

    def approvals(self, plan_id: str) -> list[dict[str, Any]]:
        return [dict(r) for r in self._all("SELECT * FROM approvals WHERE plan_id=? ORDER BY id", (plan_id,))]

    def save_correction(self, incident_id: str, kind: str, before: Any, after: Any, actor: str,
                        rationale: Optional[str], at: datetime) -> None:
        self._exec("INSERT INTO corrections (incident_id, kind, before_json, after_json, actor, rationale, at) "
                   "VALUES (?,?,?,?,?,?,?)", (incident_id, kind, _j(before), _j(after), actor, rationale, _iso(at)))

    def corrections(self, incident_id: str) -> list[dict[str, Any]]:
        return [{**dict(r), "before": _load(r["before_json"]), "after": _load(r["after_json"])}
                for r in self._all("SELECT * FROM corrections WHERE incident_id=? ORDER BY id", (incident_id,))]

    # ── agent trajectory ──────────────────────────────────────
    def append_trajectory(self, step: TrajectoryStep) -> None:
        self._exec("INSERT INTO trajectory (incident_id, step, step_json) VALUES (?,?,?)",
                   (step.incident_id, step.step, step.model_dump_json()))

    def trajectory(self, incident_id: str) -> list[TrajectoryStep]:
        return [TrajectoryStep.model_validate_json(r["step_json"])
                for r in self._all("SELECT step_json FROM trajectory WHERE incident_id=? ORDER BY step, id",
                                   (incident_id,))]

    # ── LLM cache ─────────────────────────────────────────────
    def llm_cache_get(self, input_hash: str) -> Optional[str]:
        rows = self._all("SELECT output_raw FROM llm_cache WHERE input_hash=?", (input_hash,))
        return rows[0]["output_raw"] if rows else None

    def llm_cache_put(self, input_hash: str, adapter: str, model: Optional[str], output_raw: str,
                      created_at: datetime) -> None:
        self._exec("INSERT OR REPLACE INTO llm_cache (input_hash, adapter, model, output_raw, created_at) "
                   "VALUES (?,?,?,?,?)", (input_hash, adapter, model, output_raw, _iso(created_at)))

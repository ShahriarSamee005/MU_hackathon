"""Incident service: the IncidentCommand driving port (TECHSPEC.md §3, §9, §14). Owner: Person A.

Routes and the agent loop call this; it is the only code that changes an incident. Every change goes through
lifecycle.transition() and writes a history event, so the events table tells the whole story.

Validation order for every command (TECHSPEC §14):  fields -> identifiers -> idempotency -> approval /
authorisation -> state.  Idempotency comes before state, so a replay of an applied action still answers 200 with
the original record after the incident has moved on.

Clocks: decisions use the scenario clock (FixtureClock: decision time). Event timestamps use the audit clock
(when the operator or pipeline acted), which is the only wall-clock use and never feeds a decision.
"""
from __future__ import annotations

import dataclasses
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from app.adapters.advanced_fixture import AdvancedFixture
from app.adapters.fixture_clock import FixtureClock
from app.adapters.fixture_common import FileCache
from app.adapters.fixture_telemetry import FixtureTelemetry
from app.adapters.sim_cluster import SimCluster
from app.agent.guardrails import ai_caution
from app.api.errors import ApiError, forbidden, invalid_transition, not_found, validation
from app.config import AppConfig, ConfigError, observe_settings
from app.domain import lifecycle
from app.domain.ladder import build_plan, remediation_actions
from app.domain.models import (
    ActionRecord, Attribution, ModelOutput, ObserveResult, PlannedAction, RemediationPlan, ScenarioData,
    Verification,
)
from app.domain.safety import ChainResult, SafetyContext, SafetySettings, approval_needed_by_autonomy, run_chain
from app.domain.severity import assess_impact
from app.domain.slo import recompute
from app.ports import EventRow, IncidentRow, ScenarioNotFound, TelemetryUnavailable

APPROVER_ROLES = {"sre", "platform"}
CLOSER_ROLES = {"sre", "platform"}
ATTRIBUTION_ROLES = {"sre", "platform", "service_owner"}
SEVERITY_ROLES = {"sre", "platform", "manager"}
AUTOMATIC_ACTORS = ("pipeline", "agent", "auto")
REPO_ROOT = Path(__file__).resolve().parents[3]
# Demo runs: a button label that replays a fixture scenario with a different reasoning adapter. This is UI routing,
# not decision logic: nothing downstream knows the label. R = scenario A with the fault adapter (TECHSPEC §12.4).
DEMO_RUNS: dict[str, dict[str, str]] = {
    "R": {"scenario": "A", "reasoning_adapter": "fault",
          "title": "Faulty model: scenario A with the fault adapter (every output must meet its named guardrail)"},
}
OPEN_STATUSES = {"DETECTED", "ATTRIBUTING", "ATTRIBUTED", "NEEDS_REVIEW", "PLANNING", "AWAITING_APPROVAL",
                 "EXECUTING", "VERIFYING", "ESCALATED"}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class IncidentService:
    def __init__(self, cfg: AppConfig, store, fixtures_dir: str | Path, *,
                 reasoning_factory: Optional[Callable[[Any], Any]] = None,
                 audit_clock: Callable[[], datetime] = utc_now):
        self.cfg = cfg
        self.store = store
        self.fixtures_dir = Path(fixtures_dir)
        self.fixtures_seed: Optional[int] = None
        self.reseed_root = REPO_ROOT                # where fixtures-seed-<N>/ folders are written (gitignored)
        self.audit_clock = audit_clock
        self.kill_switch = cfg.agent.autonomy.kill_switch
        self._cache = FileCache()
        self._create_lock = threading.Lock()
        self._reasoning_factory = reasoning_factory
        self._reasoning = None

    # ── configuration and sources ─────────────────────────────
    def settings(self):
        return observe_settings(self.cfg)

    def safety_settings(self) -> SafetySettings:
        s = self.cfg.slo.safety
        return SafetySettings(s.human_change_hold_minutes, s.emergency_pattern)

    def telemetry(self, reading: str, fixtures_dir: Optional[Path] = None) -> FixtureTelemetry:
        return FixtureTelemetry(fixtures_dir or self.fixtures_dir, reading, self.cfg.slo.safety.bot_authors_pattern,
                                cache=self._cache)

    def advanced(self, fixtures_dir: Optional[Path] = None) -> AdvancedFixture:
        return AdvancedFixture(fixtures_dir or self.fixtures_dir, rps=self.cfg.slo.rps,
                               emergency_pattern=self.cfg.slo.safety.emergency_pattern,
                               bot_authors_pattern=self.cfg.slo.safety.bot_authors_pattern, cache=self._cache)

    def reasoning(self):
        if self._reasoning is None:
            if self._reasoning_factory is None:
                from app.adapters.reasoning_factory import make_reasoning
                self._reasoning = make_reasoning(self.cfg.agent, cache=self.store)
            else:
                self._reasoning = self._reasoning_factory(self.cfg.agent)
        return self._reasoning

    def ai_status(self) -> dict[str, Any]:
        r = self.reasoning()
        available = getattr(r, "primary", True) is not None and not getattr(r, "startup_error", None)
        adapter = getattr(r, "adapter", None) or self.cfg.agent.reasoning.adapter
        return {"adapter": str(adapter), "available": bool(available)}

    def load_scenario(self, scenario_id: str, reading: str, fixtures_dir: Optional[Path] = None) -> ScenarioData:
        try:
            return self.telemetry(reading, fixtures_dir).load(scenario_id)
        except ScenarioNotFound:
            pass
        try:
            return self.advanced(fixtures_dir).load(scenario_id)
        except ScenarioNotFound:
            raise not_found("scenario", scenario_id, reading=reading)
        except TelemetryUnavailable as exc:
            raise ApiError(503, "SOURCE_UNAVAILABLE", f"telemetry for {scenario_id!r} is unavailable",
                           {"source": "fixtures", "reason": str(exc)})

    def scenarios(self) -> list[dict[str, Any]]:
        out = [{"id": s.id, "title": s.title, "reading_available": list(s.reading_available)}
               for s in self.telemetry(self.cfg.slo.reading).scenarios()]
        out += [{"id": s.id, "title": s.title, "reading_available": list(s.reading_available)}
                for s in self.advanced().scenarios() if (self.fixtures_dir / "advanced" / f"scenario-{s.id}.json").exists()]
        out += [{"id": k, "title": v["title"], "reading_available": ["original", "corrected"]}
                for k, v in DEMO_RUNS.items()]
        return out

    # ── incident plumbing ─────────────────────────────────────
    def incident(self, incident_id: str) -> IncidentRow:
        row = self.store.get_incident(incident_id)
        if row is None:
            raise not_found("incident", incident_id)
        return row

    def data_for(self, row: IncidentRow) -> ScenarioData:
        """The incident's own data: the scenario it replayed, from the fixtures folder it was run against (a later
        reseed never changes an existing incident's evidence)."""
        source = row.snapshot.get("source_scenario") or row.scenario_id
        folder = row.snapshot.get("fixtures_dir")
        return self.load_scenario(source, row.reading, Path(folder) if folder else None)

    def event(self, row: IncidentRow, event_type: str, actor: str, note: Optional[str] = None, *,
              entity_id: Optional[str] = None, before: Any = None, after: Any = None) -> None:
        self.store.append_event(EventRow(entity_id=entity_id or row.id, incident_id=row.id, event_type=event_type,
                                         actor=actor, at=self.audit_clock(), note=note, before=before, after=after))

    def save(self, row: IncidentRow) -> None:
        row.updated_at = self.audit_clock()
        self.store.update_incident(row)

    def move(self, row: IncidentRow, target: str) -> None:
        """The only way a status changes: through the lifecycle State, or InvalidTransition."""
        try:
            row.status = lifecycle.transition(row.status, target)
        except lifecycle.InvalidTransition as exc:
            raise invalid_transition(exc.current, exc.attempted, allowed=exc.allowed)
        self.save(row)

    def autonomy(self, row: IncidentRow) -> str:
        return "L0" if self.kill_switch else row.autonomy_level

    def require_db(self) -> None:
        if not self.store.ping():
            raise ApiError(503, "SOURCE_UNAVAILABLE", "the state store is unreachable; execution is refused "
                           "(fail closed)", {"source": "database"})

    def create_incident(self, scenario_id: str, reading: str, data: ScenarioData,
                        source_scenario: Optional[str] = None, note: str = "") -> IncidentRow:
        with self._create_lock:
            now = self.audit_clock()
            row = IncidentRow(id=self.store.next_incident_id(), scenario_id=scenario_id, reading=reading,
                              status="DETECTED", created_at=now, updated_at=now,
                              snapshot={"decision_time": data.decision_time.isoformat(),
                                        "fixtures_dir": str(self.fixtures_dir), "fixtures_seed": self.fixtures_seed,
                                        **({"source_scenario": source_scenario} if source_scenario else {})},
                              autonomy_level="L0" if self.kill_switch else self.cfg.agent.autonomy.default)
            self.store.create_incident(row)
        self.event(row, "incident_detected", "pipeline", f"scenario {scenario_id} replayed ({data.reading} reading)"
                   + (f"; {note}" if note else ""))
        return row

    # ── plan + safety ─────────────────────────────────────────
    def latest_plan(self, row: IncidentRow) -> Optional[RemediationPlan]:
        plan_id = row.snapshot.get("plan_id")
        return self.store.get_plan(plan_id) if plan_id else None

    def approved_by(self, plan: RemediationPlan, action_id: str) -> Optional[str]:
        decision = None
        for a in self.store.approvals(plan.plan_id):
            if a["action_id"] in (None, action_id):
                decision = a
        return decision["actor"] if decision and decision["decision"] == "approve" else None

    def ai_caution_for(self, row: IncidentRow) -> Optional[str]:
        out = (row.snapshot.get("ai") or {}).get("output")
        if not out:
            return None
        try:
            return ai_caution(ModelOutput.model_validate(out))
        except Exception:                                   # a stored output that no longer validates adds no caution
            return None

    def evaluate(self, row: IncidentRow, data: ScenarioData, plan: RemediationPlan) -> dict[str, ChainResult]:
        now = FixtureClock(data).now()
        caution = self.ai_caution_for(row)
        results = {}
        for action in remediation_actions(plan.actions):
            ctx = SafetyContext(action=action, now=now, revisions=data.revisions,
                                controllers=data.context.get("controllers", []), incident_autonomy=self.autonomy(row),
                                kill_switch=self.kill_switch, approved_by=self.approved_by(plan, action.action_id),
                                ai_caution=caution)
            results[action.action_id] = run_chain(ctx, self.safety_settings())
        return results

    def store_guards(self, plan: RemediationPlan, chains: dict[str, ChainResult], status: Optional[str] = None
                     ) -> RemediationPlan:
        plan = plan.model_copy(update={"guard_results": {k: c.results for k, c in chains.items()},
                                       **({"status": status} if status else {})})
        self.store.save_plan(plan)
        return plan

    def new_plan(self, row: IncidentRow, data: ScenarioData, attribution: Attribution, *, actions=None,
                 edited_by: Optional[str] = None, edit_note: Optional[str] = None) -> RemediationPlan:
        executed = frozenset(a.idempotency_key for a in self.store.actions_for(row.id))
        n = len(self.store.plans_for(row.id)) + 1
        plan = RemediationPlan(
            plan_id=f"PLAN-{row.id[4:]}-{n}", incident_id=row.id,
            actions=actions if actions is not None else build_plan(row.id, attribution, data,
                                                                   self.cfg.agent.autonomy.per_action, executed),
            guard_results={}, status="proposed", edited_by=edited_by, edit_note=edit_note)
        self.store.save_plan(plan)
        row.snapshot["plan_id"] = plan.plan_id
        self.save(row)
        return plan

    def decide(self, row: IncidentRow, data: ScenarioData, plan: RemediationPlan, actor: str = "pipeline") -> str:
        """Run the safety chain on a PLANNING incident and move it: ESCALATED (block), AWAITING_APPROVAL (hold or
        approval needed) or EXECUTING (all pass at L3). Returns the new status."""
        self.event(row, "plan_proposed", actor, " -> ".join(f"{a.action_id} {a.ladder_level} {a.target}"
                                                            + (f" {a.field.rsplit('.', 1)[-1]}={a.to_value}"
                                                               if a.field else "") for a in plan.actions),
                   entity_id=plan.plan_id)
        work = remediation_actions(plan.actions)
        if not work:
            self.store_guards(plan, {}, "escalated")
            self.move(row, "ESCALATED")
            self.event(row, "incident_escalated", actor, "no safe remediation left on the ladder; a human owns "
                       "the outcome", after=self.evidence_bundle(row))
            return row.status
        chains = self.evaluate(row, data, plan)
        blocks = [r for c in chains.values() for r in c.blocks]
        if blocks:
            self.store_guards(plan, chains, "escalated")
            for c in chains.values():
                for r in c.blocks:
                    self.event(row, "action_refused", actor, r.reason, entity_id=c.action_id, after=r.detail)
            self.move(row, "ESCALATED")
            self.event(row, "incident_escalated", actor, f"safety refusal a human must own: "
                       f"{', '.join(sorted({r.guard for r in blocks}))}", after=self.evidence_bundle(row))
            return row.status
        if all(c.can_execute for c in chains.values()):
            self.store_guards(plan, chains, "approved")
            self.move(row, "EXECUTING")
            return row.status
        self.store_guards(plan, chains, "awaiting_approval")
        holds = sorted({r.guard for c in chains.values() for r in c.holds} | {"approval"})
        self.move(row, "AWAITING_APPROVAL")
        self.event(row, "approval_requested", actor, f"needs a named human's approval ({', '.join(holds)})",
                   entity_id=plan.plan_id,
                   after={k: [r.model_dump() for r in c.refused()] for k, c in chains.items()})
        return row.status

    def evidence_bundle(self, row: IncidentRow) -> dict[str, Any]:
        snap = row.snapshot
        attribution = snap.get("attribution") or {}
        return {"observe": {k: (snap.get("observe") or {}).get(k) for k in
                            ("user_visible_errors", "user_visible_total", "user_visible_error_rate")},
                "burn": ((snap.get("observe") or {}).get("burn") or {}).get("short_burn"),
                "attribution": {k: attribution.get(k) for k in ("outcome", "mechanism", "object_kind", "object_name",
                                                                "change_event", "missing_evidence")},
                "evidence": [e.get("id") for e in attribution.get("evidence", [])],
                "verifications": snap.get("verifications", []),
                "actions": [a.model_dump(mode="json") for a in self.store.actions_for(row.id)]}

    # ── commands ──────────────────────────────────────────────
    def approve(self, incident_id: str, plan_id: str, action_id: Optional[str], decision: str, actor: str,
                role: str, rationale: Optional[str]) -> None:
        if decision not in ("approve", "reject", "escalate"):
            raise validation(["decision"], "decision must be approve, reject or escalate")
        row = self.incident(incident_id)
        plan = self.store.get_plan(plan_id)
        if plan is None or plan.incident_id != incident_id:
            raise not_found("plan", plan_id, incident_id=incident_id)
        targets = remediation_actions(plan.actions)
        if action_id is not None:
            targets = [a for a in plan.actions if a.action_id == action_id]
            if not targets:
                raise not_found("action", action_id, plan_id=plan_id)
        if role not in APPROVER_ROLES:
            raise forbidden(" or ".join(sorted(APPROVER_ROLES)), role)
        if row.status != "AWAITING_APPROVAL":
            raise invalid_transition(row.status, {"approve": "EXECUTING", "reject": "NEEDS_REVIEW",
                                                  "escalate": "ESCALATED"}[decision], reason="no approval is pending")
        data = self.data_for(row)
        if decision == "approve":
            chains = self.evaluate(row, data, plan)
            blocks = [r for a in targets for r in chains.get(a.action_id, ChainResult(a.action_id)).blocks]
            if blocks:
                raise self._block_error(blocks[0])
        at = self.audit_clock()
        for a in targets:
            self.store.save_approval(plan_id, a.action_id if action_id else None, decision, actor, role, rationale, at)
            if action_id is None:
                break
        self.event(row, "approval_recorded", actor, f"{decision} {action_id or 'plan ' + plan_id}"
                   + (f": {rationale}" if rationale else ""), entity_id=plan_id,
                   after={"decision": decision, "role": role, "action_id": action_id})
        if decision == "approve":
            self.store_guards(plan, self.evaluate(row, data, plan), "approved")
            self.move(row, "EXECUTING")
        elif decision == "reject":
            self.store_guards(plan, self.evaluate(row, data, plan), "rejected")
            self.move(row, "NEEDS_REVIEW")
        else:
            self.store_guards(plan, self.evaluate(row, data, plan), "escalated")
            self.move(row, "ESCALATED")
            self.event(row, "incident_escalated", actor, f"escalated by {actor}"
                       + (f": {rationale}" if rationale else ""), after=self.evidence_bundle(row))

    def _block_error(self, guard) -> ApiError:
        if guard.guard == "self_heal_owner":
            return ApiError(409, "CONTROLLER_CONFLICT", guard.reason,
                            {"controller": guard.detail.get("controller"), "path": guard.detail.get("path"),
                             "guard": guard.guard})
        return ApiError(409, "GUARD_REFUSED", guard.reason, {"guard": guard.guard, **guard.detail})

    def execute(self, incident_id: str, plan_id: str, action_id: str, action: str, target: str, actor: str,
                idempotency_key: str) -> tuple[ActionRecord, bool]:
        # identifiers
        row = self.incident(incident_id)
        plan = self.store.get_plan(plan_id)
        if plan is None or plan.incident_id != incident_id:
            raise not_found("plan", plan_id, incident_id=incident_id)
        planned = next((a for a in plan.actions if a.action_id == action_id), None)
        if planned is None:
            raise not_found("action", action_id, plan_id=plan_id)
        mismatch = [f for f, got, want in (("action", action, planned.action), ("target", target, planned.target),
                                           ("idempotency_key", idempotency_key, planned.idempotency_key))
                    if got != want]
        if mismatch:
            raise validation(mismatch, f"{', '.join(mismatch)} do not match {action_id} in {plan_id}")
        # idempotency (before approval and state, so a legitimate retry is never a 409)
        existing = self.store.action_by_key(idempotency_key)
        if existing is not None:
            self.event(row, "action_replayed", actor, f"duplicate submission of {action_id} ({idempotency_key}); "
                       "original outcome returned, no second effect", entity_id=action_id,
                       after={"original_executed_at": existing.executed_at.isoformat()})
            return existing, True
        # approval / authorisation
        self.require_db()
        if planned.ladder_level == "escalate":
            raise validation(["action_id"], "the escalate rung is not executed; use POST /approvals with "
                             "decision=escalate")
        data = self.data_for(row)
        chain = self.evaluate(row, data, plan)[action_id]
        if chain.stopped:
            self.event(row, "action_refused", actor, chain.guard("autonomy").reason, entity_id=action_id)
            raise ApiError(403, "FORBIDDEN", chain.guard("autonomy").reason,
                           {"required": "kill switch off and autonomy above L0", "guard": "autonomy"})
        if chain.blocks:
            self.event(row, "action_refused", actor, chain.blocks[0].reason, entity_id=action_id,
                       after=chain.blocks[0].detail)
            raise self._block_error(chain.blocks[0])
        if chain.approval_missing:
            recency = chain.guard("human_recency")
            detail = {"approver_role": "sre or platform", "current_status": row.status,
                      "holds": [r.guard for r in chain.holds]}
            if recency is not None and recency.verdict == "refuse":
                detail.update(author=recency.detail.get("author"), changed_at=recency.detail.get("changed_at"),
                              age_minutes=recency.detail.get("age_minutes"), state_left_in=row.status)
            self.event(row, "action_refused", actor, chain.guard("approval").reason, entity_id=action_id,
                       after=detail)
            automatic_path = not approval_needed_by_autonomy(planned, self.autonomy(row))
            if automatic_path and recency is not None and recency.verdict == "refuse":
                raise ApiError(409, "RECENT_HUMAN_CHANGE", recency.reason, detail)
            raise ApiError(409, "APPROVAL_MISSING", f"{action_id} needs a named human's approval before it runs",
                           detail)
        # state
        if row.status != "EXECUTING":
            self.event(row, "action_refused", actor, f"{action_id} cannot run while the incident is {row.status}",
                       entity_id=action_id)
            raise invalid_transition(row.status, "EXECUTING", action_id=action_id)
        # execute (simulated), once
        sim = SimCluster(data, self.settings(), self._attribution(row), self.store.actions_for(row.id))
        result = sim.apply(planned, dry_run=False)
        failed = bool(result.after.get("reverted_by"))
        record = ActionRecord(action_id=action_id, plan_id=plan_id, incident_id=incident_id,
                              idempotency_key=idempotency_key, actor=actor, executed_at=self.audit_clock(),
                              before=result.before, after=result.after, outcome="failed" if failed else "applied",
                              simulated=True)
        self.store.save_action(record)
        self.event(row, "action_executed", actor, f"{action_id} {planned.action} {planned.target} "
                   f"{(planned.field or '').rsplit('.', 1)[-1]} {result.before.get('value')} -> "
                   f"{result.after.get('value')} ({result.note})", entity_id=action_id,
                   before=result.before, after=result.after)
        if failed:
            self.move(row, "ESCALATED")
            self.event(row, "incident_escalated", "pipeline", f"{action_id} did not stick: {result.note}",
                       after=self.evidence_bundle(row))
            return record, False
        done = {a.action_id for a in self.store.actions_for(row.id) if a.plan_id == plan_id}
        if all(a.action_id in done for a in remediation_actions(plan.actions)):
            self.store_guards(plan, self.evaluate(row, data, plan), "executed")
            self.move(row, "VERIFYING")
        return record, False

    def _attribution(self, row: IncidentRow) -> Attribution:
        return Attribution.model_validate(row.snapshot["attribution"])

    def verify(self, incident_id: str, actor: str) -> Verification:
        row = self.incident(incident_id)
        if row.status != "VERIFYING":
            raise invalid_transition(row.status, "VERIFYING", reason="verification runs after the actions")
        data = self.data_for(row)
        sim = SimCluster(data, self.settings(), self._attribution(row), self.store.actions_for(row.id))
        post = sim.observe_after()
        cause, symptom = sim.cause_removed(), post.burn.short_burn < 1
        v = Verification(cause_removed=cause, symptom_resolved=symptom, post_action_burn=post.burn.short_burn,
                         note=(f"cause {'removed' if cause else 'still present'}; post-action user-visible "
                               f"{post.user_visible_errors:,}/{post.user_visible_total:,}, burn "
                               f"{post.burn.short_burn:.2f}x ({'below' if symptom else 'at or above'} 1x)"),
                         verified_at=self.audit_clock())
        row.snapshot["verification"] = v.model_dump(mode="json")
        row.snapshot.setdefault("verifications", []).append(v.model_dump(mode="json"))
        self.save(row)
        if cause and symptom:
            self.event(row, "recovery_verified", actor, v.note, after=v.model_dump(mode="json"))
            return v
        self.event(row, "verification_failed", actor, v.note, after=v.model_dump(mode="json"))
        if row.retries_used < self.cfg.agent.max_retries:
            row.retries_used += 1
            self.move(row, "PLANNING")
            plan = self.new_plan(row, data, self._attribution(row))
            self.decide(row, data, plan)
        else:
            self.move(row, "ESCALATED")
            self.event(row, "incident_escalated", "pipeline", f"not recovered after {row.retries_used} retr"
                       f"{'y' if row.retries_used == 1 else 'ies'} (max {self.cfg.agent.max_retries}); "
                       "a human owns it", after=self.evidence_bundle(row))
        return v

    def close(self, incident_id: str, actor: str, role: str, note: Optional[str]) -> None:
        row = self.incident(incident_id)
        if role not in CLOSER_ROLES:
            raise forbidden(" or ".join(sorted(CLOSER_ROLES)), role)
        v = row.snapshot.get("verification")
        if not v or not (v.get("cause_removed") and v.get("symptom_resolved")):
            self.event(row, "closure_refused", actor, "no recovered verification is recorded; verify first")
            raise ApiError(409, "NO_VERIFICATION", "a recovered verification must be recorded before closing",
                           {"current_status": row.status, "verification": v})
        if row.status != "VERIFYING":
            self.event(row, "closure_refused", actor, f"cannot close from {row.status}")
            raise invalid_transition(row.status, "RESOLVED")
        observe = row.snapshot.get("observe") or {}
        row.budget_consumed = observe.get("budget_consumed")
        row.budget_consumed_pct = observe.get("budget_consumed_pct")
        row.snapshot["closure"] = {"actor": actor, "role": role, "note": note, "at": self.audit_clock().isoformat(),
                                   "budget_consumed": row.budget_consumed,
                                   "budget_consumed_pct": row.budget_consumed_pct}
        self.move(row, "RESOLVED")
        self.event(row, "incident_resolved", actor, f"closed by {actor}: recovery verified; error budget consumed "
                   f"{row.budget_consumed:,} requests ({(row.budget_consumed_pct or 0):.2f}% of the window)"
                   + (f". {note}" if note else ""), after=row.snapshot["closure"])

    def reopen(self, incident_id: str, actor: str, role: str, reason: str) -> None:
        row = self.incident(incident_id)
        if role not in CLOSER_ROLES:
            raise forbidden(" or ".join(sorted(CLOSER_ROLES)), role)
        closure = row.snapshot.get("closure")
        self.move(row, "ATTRIBUTING")
        row.snapshot.setdefault("closures", []).append(closure)
        row.snapshot["closure"] = None
        row.snapshot["verification"] = None
        self.save(row)
        self.event(row, "incident_reopened", actor, f"reopened: {reason}", before=closure)

    def attribution_decision(self, incident_id: str, decision: str, correction: Optional[dict], actor: str,
                             role: str, rationale: Optional[str]) -> None:
        if decision not in ("confirm", "correct", "decline"):
            raise validation(["decision"], "decision must be confirm, correct or decline")
        if decision == "correct" and not correction:
            raise validation(["correction"], "a correction is required when decision=correct")
        row = self.incident(incident_id)
        if role not in ATTRIBUTION_ROLES:
            raise forbidden(" or ".join(sorted(ATTRIBUTION_ROLES)), role)
        before = row.snapshot.get("attribution")
        if decision == "confirm":
            self.event(row, "cause_attributed", actor, f"confirmed by {actor}" + (f": {rationale}" if rationale else ""))
            return
        if decision == "decline":
            if row.status == "AWAITING_APPROVAL":
                self.move(row, "NEEDS_REVIEW")
            self.store.save_correction(row.id, "attribution", before, None, actor, rationale, self.audit_clock())
            self.event(row, "cause_declined", actor, f"declined by {actor}" + (f": {rationale}" if rationale else ""))
            return
        if row.status == "AWAITING_APPROVAL":
            self.move(row, "NEEDS_REVIEW")
        if row.status != "NEEDS_REVIEW":
            raise invalid_transition(row.status, "ATTRIBUTING", reason="a correction is applied from NEEDS_REVIEW")
        allowed = {"object_kind", "object_name", "fields", "change_event", "mechanism"}
        unknown = sorted(set(correction) - allowed)
        if unknown:
            raise validation(unknown, f"correction may only change {sorted(allowed)}")
        corrected = Attribution.model_validate({**(before or {}), **correction, "outcome": "attributed",
                                                "wording": "caused_by", "missing_evidence": []})
        self.store.save_correction(row.id, "attribution", before, corrected.model_dump(mode="json"), actor, rationale,
                                   self.audit_clock())
        self.event(row, "correction_recorded", actor, f"attribution corrected by {actor}"
                   + (f": {rationale}" if rationale else ""), before=before, after=correction)
        self.move(row, "ATTRIBUTING")
        row.snapshot["attribution"] = corrected.model_dump(mode="json")
        self.move(row, "ATTRIBUTED")
        self.event(row, "cause_attributed", actor, f"{corrected.object_kind}/{corrected.object_name} (human correction)")
        self.move(row, "PLANNING")
        data = self.data_for(row)
        self.decide(row, data, self.new_plan(row, data, corrected), actor)

    def patch(self, incident_id: str, severity: Optional[str], status: Optional[str], reason: Optional[str],
              actor: str, role: str) -> None:
        if not reason:
            raise validation(["reason"], "a reason is required")
        if severity is None and status is None:
            raise validation(["severity", "status"], "give severity or status")
        row = self.incident(incident_id)
        if role not in SEVERITY_ROLES:
            raise forbidden(" or ".join(sorted(SEVERITY_ROLES)), role)
        if severity is not None:
            if severity not in ("SEV-1", "SEV-2", "SEV-3", "UNATTRIBUTED"):
                raise validation(["severity"], "severity must be SEV-1, SEV-2, SEV-3 or UNATTRIBUTED")
            before = {"severity": row.severity, "severity_reason": row.severity_reason}
            row.severity, row.severity_reason = severity, f"{reason} (set by {actor})"
            self.save(row)
            self.store.save_correction(row.id, "severity", before, {"severity": severity}, actor, reason,
                                       self.audit_clock())
            self.event(row, "severity_changed", actor, f"{before['severity']} -> {severity}: {reason}",
                       before=before, after={"severity": severity})
        if status is not None:
            if status != "NEEDS_REVIEW":
                raise validation(["status"], "status may only be set to NEEDS_REVIEW here")
            self.move(row, status)
            self.event(row, "cause_declined", actor, f"moved back to review: {reason}")

    def plans(self, incident_id: str, edit: Optional[list[dict]], actor: str, role: str,
              note: Optional[str]) -> RemediationPlan:
        row = self.incident(incident_id)
        if role not in APPROVER_ROLES:
            raise forbidden(" or ".join(sorted(APPROVER_ROLES)), role)
        if row.status not in ("PLANNING", "AWAITING_APPROVAL", "ESCALATED"):
            raise invalid_transition(row.status, "PLANNING")
        data = self.data_for(row)
        attribution = self._attribution(row)
        actions = None
        if edit is not None:
            try:
                actions = [PlannedAction.model_validate(a) for a in edit]
            except Exception as exc:
                raise validation(["edit"], f"edited actions do not match PlannedAction: {exc}")
            before = self.latest_plan(row)
            self.store.save_correction(row.id, "plan", before.model_dump(mode="json") if before else None,
                                       [a.model_dump(mode="json") for a in actions], actor, note, self.audit_clock())
            self.event(row, "correction_recorded", actor, f"plan edited by {actor}" + (f": {note}" if note else ""))
        if row.status == "ESCALATED":
            self.move(row, "PLANNING")
            self.event(row, "plan_proposed", actor, f"{actor} resumed ownership; re-planning")
        plan = self.new_plan(row, data, attribution, actions=actions, edited_by=actor if edit is not None else None,
                             edit_note=note)
        if row.status == "AWAITING_APPROVAL":
            chains = self.evaluate(row, data, plan)
            blocks = [r for c in chains.values() for r in c.blocks]
            plan = self.store_guards(plan, chains, "escalated" if blocks else "awaiting_approval")
            self.event(row, "plan_proposed", actor, f"edited plan {plan.plan_id}: "
                       + ("blocked: " + ", ".join(sorted({r.guard for r in blocks})) if blocks else "awaiting approval"),
                       entity_id=plan.plan_id)
            return plan
        self.decide(row, data, plan, actor)
        return self.store.get_plan(plan.plan_id)

    def set_kill_switch(self, on: bool, actor: str) -> dict[str, bool]:
        before = self.kill_switch
        self.kill_switch = bool(on)
        for row in self.store.list_incidents():
            if row.status not in OPEN_STATUSES:
                continue
            level = "L0" if on else self.cfg.agent.autonomy.default
            if row.autonomy_level != level:
                old, row.autonomy_level = row.autonomy_level, level
                self.save(row)
                self.event(row, "autonomy_changed", actor, f"{old} -> {level} (kill switch {'on' if on else 'off'})",
                           before={"autonomy_level": old}, after={"autonomy_level": level})
        self.store.append_event(EventRow(entity_id="agent", incident_id=None, event_type="kill_switch_changed",
                                         actor=actor, at=self.audit_clock(),
                                         note=f"kill switch {'on' if on else 'off'}: every open incident at "
                                              f"{'L0' if on else self.cfg.agent.autonomy.default}",
                                         before={"on": before}, after={"on": self.kill_switch}))
        return {"on": self.kill_switch}

    def update_config(self, patch: dict[str, Any], actor: str = "operator") -> dict[str, Any]:
        allowed = {"objective", "reading", "long_window_assumption", "exclusions", "reasoning_adapter", "autonomy",
                   "kill_switch"}
        unknown = sorted(set(patch) - allowed)
        if unknown:
            raise validation(unknown, f"only {sorted(allowed)} may be changed")
        slo, agent = self.cfg.slo, self.cfg.agent
        try:
            if "objective" in patch:
                value = float(patch["objective"])
                if not 0 < value < 1:
                    raise ValueError("objective must be between 0 and 1")
                slo = dataclasses.replace(slo, services={k: dataclasses.replace(s, objective=value)
                                                         for k, s in slo.services.items()})
            if "reading" in patch:
                if patch["reading"] not in ("original", "corrected"):
                    raise ValueError("reading must be original or corrected")
                slo = dataclasses.replace(slo, reading=patch["reading"])
            if "long_window_assumption" in patch:
                if patch["long_window_assumption"] not in ("sustained", "clean_prior"):
                    raise ValueError("long_window_assumption must be sustained or clean_prior")
                slo = dataclasses.replace(slo, long_window_assumption=patch["long_window_assumption"])
            if "exclusions" in patch:
                enabled = {e["id"]: bool(e["enabled"]) for e in patch["exclusions"]}
                slo = dataclasses.replace(slo, exclusions=[dataclasses.replace(e, enabled=enabled.get(e.id, e.enabled))
                                                           for e in slo.exclusions])
            if "reasoning_adapter" in patch:
                if patch["reasoning_adapter"] not in ("rules", "llm", "fault"):
                    raise ValueError("reasoning_adapter must be rules, llm or fault")
                agent = dataclasses.replace(agent, reasoning=dataclasses.replace(agent.reasoning,
                                                                                 adapter=patch["reasoning_adapter"]))
                self._reasoning = None
            if "autonomy" in patch:
                if patch["autonomy"] not in ("L0", "L1", "L2", "L3"):
                    raise ValueError("autonomy must be L0, L1, L2 or L3")
                agent = dataclasses.replace(agent, autonomy=dataclasses.replace(agent.autonomy,
                                                                                default=patch["autonomy"]))
        except (ValueError, KeyError, TypeError, ConfigError) as exc:
            raise validation(sorted(patch), str(exc))
        self.cfg = dataclasses.replace(self.cfg, slo=slo, agent=agent)
        if "kill_switch" in patch:
            self.set_kill_switch(bool(patch["kill_switch"]), actor)
        summary = []
        for row in self.store.list_incidents():
            data = self.data_for(row)
            observe = recompute(data, self.settings())
            row.snapshot["observe"] = observe.model_dump(mode="json")
            self.save(row)
            self.event(row, "indicator_computed", actor, f"recomputed after config change {sorted(patch)}: burn "
                       f"{observe.burn.short_burn:.1f}x, objective {observe.objective}")
            summary.append({"incident_id": row.id, "burn": observe.burn.short_burn, "sli": observe.sli,
                            "is_burning": observe.is_burning})
        return {"config": self.config_view(), "recompute": summary}

    def config_view(self) -> dict[str, Any]:
        folder = self.fixtures_dir
        shown = str(folder.relative_to(REPO_ROOT)) if folder.is_relative_to(REPO_ROOT) else str(folder)
        return {"slo": dataclasses.asdict(self.cfg.slo),
                "agent": {**dataclasses.asdict(self.cfg.agent), "kill_switch": self.kill_switch},
                "fixtures": {"dir": shown, "seed": self.fixtures_seed}}

    def evidence(self, incident_id: str, evidence_id: str) -> dict[str, Any]:
        data = self.data_for(self.incident(incident_id))
        for kind, records in (("metric", data.metrics), ("log", data.logs), ("span", data.spans),
                              ("revision", data.revisions), ("change_event", data.change_events),
                              ("request", data.requests)):
            for r in records:
                if r.id == evidence_id:
                    return {"kind": kind, "record": r.model_dump(mode="json")}
        raise not_found("evidence", evidence_id, incident_id=incident_id)

    # ── read models ───────────────────────────────────────────
    def display(self, dt: Optional[datetime | str]) -> Optional[str]:
        if dt is None:
            return None
        if isinstance(dt, str):
            dt = datetime.fromisoformat(dt)
        offset = self.cfg.slo.timezone.display
        sign = -1 if offset.startswith("-") else 1
        hours, minutes = offset.lstrip("+-").split(":")
        return dt.astimezone(timezone(sign * timedelta(hours=int(hours), minutes=int(minutes)))).isoformat()

    def history(self, entity_id: str) -> list[dict[str, Any]]:
        import json
        return [{"id": e.id, "entity_id": e.entity_id, "incident_id": e.incident_id, "event_type": e.event_type,
                 "actor": e.actor, "at": self.display(e.at), "note": e.note, "before": e.before, "after": e.after,
                 "before_json": None if e.before is None else json.dumps(e.before, default=str),
                 "after_json": None if e.after is None else json.dumps(e.after, default=str)}
                for e in self.store.events(entity_id)]

    def summary(self, row: IncidentRow) -> dict[str, Any]:
        snap = row.snapshot
        return {"id": row.id, "scenario_id": row.scenario_id, "reading": row.reading, "status": row.status,
                "severity": row.severity, "service": self.settings().service,
                "failing_edge": (snap.get("attribution") or {}).get("failing_edge"),
                "burn": ((snap.get("observe") or {}).get("burn") or {}).get("short_burn"),
                "budget_consumed_pct": row.budget_consumed_pct
                if row.budget_consumed_pct is not None else (snap.get("observe") or {}).get("budget_consumed_pct"),
                "manual_review": row.manual_review, "created_at": self.display(row.created_at),
                "updated_at": self.display(row.updated_at)}

    def detail(self, incident_id: str) -> dict[str, Any]:
        row = self.incident(incident_id)
        snap = row.snapshot
        observe = snap.get("observe") or {}
        plan = self.latest_plan(row)
        consumed = row.budget_consumed if row.budget_consumed is not None else observe.get("budget_consumed")
        pct = row.budget_consumed_pct if row.budget_consumed_pct is not None else observe.get("budget_consumed_pct")
        return {
            "id": row.id, "scenario_id": row.scenario_id, "reading": row.reading, "status": row.status,
            "severity": row.severity, "severity_reason": row.severity_reason, "autonomy_level": self.autonomy(row),
            "manual_review": row.manual_review, "decision_time": self.display(snap.get("decision_time")),
            "observe": snap.get("observe"), "attribution": snap.get("attribution"), "impact": snap.get("impact"),
            "ai": snap.get("ai"), "injections": snap.get("injections", []),
            "plan": plan.model_dump(mode="json") if plan else None,
            "actions": [a.model_dump(mode="json") for a in self.store.actions_for(row.id)],
            "verification": snap.get("verification"),
            "budget": {"consumed": consumed, "consumed_pct": round(pct, 2) if pct is not None else None,
                       "remaining_pct": round(100 - pct, 2) if pct is not None else None},
            "closure": snap.get("closure"),
            "history": self.history(row.id),
        }

    # ── pipeline entry (the agent loop does the work) ─────────
    def start_run(self, scenario_id: str, reading: Optional[str]) -> tuple[IncidentRow, ScenarioData, Any]:
        """Create the incident; returns (row, data, reasoning) where reasoning is a per-run adapter or None."""
        reading = reading or self.cfg.slo.reading
        if reading not in ("original", "corrected"):
            raise validation(["reading"], "reading must be original or corrected")
        demo = DEMO_RUNS.get(scenario_id)
        if demo is None:
            data = self.load_scenario(scenario_id, reading)
            return self.create_incident(scenario_id, reading, data), data, None
        data = self.load_scenario(demo["scenario"], reading)
        from app.adapters.reasoning_factory import make_reasoning
        agent = dataclasses.replace(self.cfg.agent, reasoning=dataclasses.replace(self.cfg.agent.reasoning,
                                                                                  adapter=demo["reasoning_adapter"]))
        reasoning = make_reasoning(agent)                      # a fresh adapter per run: the replay starts at F1
        row = self.create_incident(scenario_id, reading, data, source_scenario=demo["scenario"],
                                   note=f"replays {demo['scenario']} with the {demo['reasoning_adapter']} reasoning "
                                        "adapter")
        return row, data, reasoning

    def reseed(self, seed: int) -> dict[str, Any]:
        """Regenerate the fixtures with another seed (judges do this) and point new runs at them. Existing incidents
        keep the folder they were run against."""
        if not isinstance(seed, int) or isinstance(seed, bool) or not 0 <= seed < 2 ** 31:
            raise validation(["seed"], "seed must be an integer between 0 and 2147483647")
        tool = REPO_ROOT / "tools" / "make_fixtures.py"
        if not tool.is_file():
            raise ApiError(503, "SOURCE_UNAVAILABLE", "tools/make_fixtures.py is missing", {"source": "fixtures"})
        out = Path(self.reseed_root) / f"fixtures-seed-{seed}"
        if not (out / "index.json").is_file():
            done = subprocess.run([sys.executable, str(tool), "--seed", str(seed), "--out", str(out)],
                                  capture_output=True, text=True, timeout=600)
            if done.returncode != 0:
                raise ApiError(503, "SOURCE_UNAVAILABLE", "fixture generation failed",
                               {"source": "fixtures", "stderr": done.stderr[-500:]})
        self.fixtures_dir, self.fixtures_seed = out, seed
        self._cache = FileCache()
        shown = str(out.relative_to(REPO_ROOT)) if out.is_relative_to(REPO_ROOT) else str(out)
        return {"fixtures_dir": shown, "seed": seed}

    def record_observe(self, row: IncidentRow, observe: ObserveResult) -> None:
        row.snapshot["observe"] = observe.model_dump(mode="json")
        self.save(row)

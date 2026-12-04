"""Bounded agent loop (TECHSPEC.md §11, APPFLOW.md §1). Owner: Person A.

Fixed tool sequence, one TrajectoryStep per step:

  query_metrics        Observe: SLI, exclusions, budget, burn, tiers           -> indicator_computed
  query_logs           input guardrail: flag_injections on logs, commits, spans -> injection_flagged
  list_changes         the configuration revisions and change events in scope
  propose_attribution  rules: mechanism -> location -> direction -> timing; severity, blast radius
                       not burning on any covered tier -> NO_PAGE (attributed for the record)       END
  reasoning.analyse    the AI call, screened by Person B's guardrails: an analysis goes through screen_analysis
                       (policy -> output), an action proposal through screen_proposal (output -> policy -> tool ->
                       budget). A rejected or unavailable model falls back to rules and sets manual_review.
                       The scripted fault adapter (scenario R) is re-asked after each rejection, so every faulty
                       output meets its named guardrail, until the budget layer stops the agent.
                       ranked / abstained -> NEEDS_REVIEW                                            WAIT
  propose_plan         the recovery ladder (budget: identical plans are counted)
  safety_chain         the guards decide: ESCALATED | AWAITING_APPROVAL | EXECUTING (all pass at L3)
  apply_simulated_action + verify   only on the L3 path

Limits enforced in code, outside the model: the kill switch is checked before every step (it stops the loop at L0);
every step and tool call counts against agent.yaml budgets (Person B's BudgetTracker); every tool name is checked
against the allowlist. Any breach stops the agent and escalates with the trajectory. The loop never sets a status:
it calls the service, which goes through the lifecycle.
"""
from __future__ import annotations

import json
from typing import Any, Optional

from app.adapters.fixture_clock import FixtureClock
from app.adapters.reasoning_input import build_reasoning_input, known_ids
from app.adapters.rules_reasoning import RulesReasoning
from app.agent.guardrails import (
    BudgetTracker, Rejection, flag_injections, plan_hash, screen_analysis, screen_proposal,
)
from app.agent.tools import Toolbox
from app.domain import lifecycle
from app.domain.attribution import attribute
from app.domain.ladder import LADDER, remediation_actions
from app.domain.models import GuardrailVerdict, ScenarioData
from app.domain.severity import assess_impact
from app.domain.slo import recompute
from app.ports import IncidentRow


class StopAgent(Exception):
    def __init__(self, rejection: Rejection):
        super().__init__(rejection.reason)
        self.rejection = rejection


class AgentLoop:
    def __init__(self, service):
        self.svc = service
        self.reasoning = None

    # ── entry ─────────────────────────────────────────────────
    def run(self, incident_id: str, data: ScenarioData, reasoning: Any = None) -> None:
        """reasoning: a per-run adapter (scenario R forces the fault adapter); default is the configured one."""
        svc = self.svc
        self.reasoning = reasoning
        row = svc.incident(incident_id)
        tb = Toolbox(row.id, svc.cfg.agent.tools, BudgetTracker(svc.cfg.agent.budgets),
                     svc.store.append_trajectory, svc.audit_clock)
        try:
            self._run(row, data, tb)
        except StopAgent as stop:
            self._stopped(svc.incident(incident_id), stop.rejection)
        except Exception as exc:                                       # never leave an incident silently half-done
            row = svc.incident(incident_id)
            row.manual_review = True
            svc.save(row)
            tb.note("pipeline", f"error: {type(exc).__name__}: {exc}")
            svc.event(row, "incident_escalated", "pipeline", f"pipeline error, a human must take over: "
                      f"{type(exc).__name__}: {exc}")
            self._park(row)

    # ── the steps ─────────────────────────────────────────────
    def _gate(self, tb: Toolbox, row: IncidentRow) -> bool:
        """Kill switch, checked before every step. True = stop here (observe and explain only)."""
        if self.svc.kill_switch:
            tb.note("kill_switch", f"stopped before the next step: kill switch on (L0), incident left {row.status}",
                    [GuardrailVerdict(layer="policy", verdict="stop", reason="kill switch on")])
            return True
        return False

    def _call(self, tb: Toolbox, tool: str, args: dict[str, Any], fn, summarise, allowlisted: bool = True):
        out = tb.call(tool, args, fn, summarise, allowlisted=allowlisted)
        if not out.ok:
            raise StopAgent(out.rejection)
        return out.result

    def _run(self, row: IncidentRow, data: ScenarioData, tb: Toolbox) -> None:
        svc = self.svc
        settings = svc.settings()
        scope = {"scenario": row.scenario_id, "reading": row.reading,
                 "window": [data.window_start.isoformat(), data.window_end.isoformat()]}

        if self._gate(tb, row):
            return
        observe = self._call(tb, "query_metrics", scope, lambda: recompute(data, settings),
                             lambda o: f"user-visible {o.user_visible_errors}/{o.user_visible_total}, burn "
                                       f"{o.burn.short_burn:.1f}x, burning={o.is_burning}")
        svc.record_observe(row, observe)
        svc.event(row, "indicator_computed", "agent", f"user-visible {observe.user_visible_errors:,}/"
                  f"{observe.user_visible_total:,} = {observe.user_visible_error_rate:.2%}, burn "
                  f"{observe.burn.short_burn:.1f}x ({observe.burn.assumption}); tiers firing: "
                  f"{[t.tier for t in observe.burn.tiers if t.fires] or 'none'}")

        if self._gate(tb, row):
            return
        injections = self._call(tb, "query_logs", scope, lambda: flag_injections(self._texts(data)),
                                lambda found: f"{len(found)} suspected injection(s) flagged, kept as data")
        row.snapshot["injections"] = injections
        svc.save(row)
        for inj in injections:
            svc.event(row, "injection_flagged", "agent", f"{inj['source']}: instructions found in evidence; "
                      "flagged, not followed", after=inj)

        if self._gate(tb, row):
            return
        self._call(tb, "list_changes", scope, lambda: (len(data.revisions), data.context.get("sources_searched")),
                   lambda r: f"{r[0]} configuration revision(s); sources searched: {r[1]}")

        if self._gate(tb, row):
            return
        attribution, impact = self._call(
            tb, "propose_attribution", scope,
            lambda: (lambda a: (a, assess_impact(data, observe, a, settings)))(attribute(data, observe)),
            lambda r: f"{r[0].outcome}: {r[0].mechanism} {r[0].object_kind}/{r[0].object_name}; {r[1].severity}")
        row.snapshot["attribution"] = attribution.model_dump(mode="json")
        row.snapshot["impact"] = impact.model_dump(mode="json")
        row.severity, row.severity_reason = impact.severity, impact.severity_reason
        svc.save(row)

        if not observe.is_burning:
            self._attribution_event(row, attribution)
            svc.event(row, "severity_changed", "agent", f"{impact.severity}: {impact.severity_reason}")
            svc.move(row, "NO_PAGE")
            svc.event(row, "no_page_recorded", "agent", "user-visible SLO not burning on any tier the data covers; "
                      "recorded with its attribution and severity")
            return

        svc.move(row, "ATTRIBUTING")
        if self._gate(tb, row):
            return
        self._analyse(row, data, attribution, tb)
        self._attribution_event(row, attribution)
        svc.event(row, "severity_changed", "agent", f"{impact.severity}: {impact.severity_reason}")
        if attribution.outcome != "attributed":
            svc.move(row, "NEEDS_REVIEW")
            return
        svc.move(row, "ATTRIBUTED")

        if self._gate(tb, row):
            return
        plan = self._call(tb, "propose_plan", {**scope, "mechanism": attribution.mechanism},
                          lambda: svc.new_plan(row, data, attribution),
                          lambda p: f"{p.plan_id}: " + ", ".join(f"{a.ladder_level} {a.target}" for a in p.actions))
        for action in remediation_actions(plan.actions):
            rej = tb.budget.plan(plan_hash(action.model_dump()))
            if rej:
                raise StopAgent(rej)
        svc.move(row, "PLANNING")

        if self._gate(tb, row):
            return
        status = self._call(tb, "safety_chain", {"plan": plan.plan_id}, lambda: svc.decide(row, data, plan, "agent"),
                            lambda s: f"incident -> {s}", allowlisted=False)
        if status != "EXECUTING":
            return
        for action in remediation_actions(plan.actions):           # L3 path only: all guards passed
            if self._gate(tb, svc.incident(row.id)):
                return
            self._call(tb, "apply_simulated_action",
                       {"dry_run": False, "idempotency_key": action.idempotency_key, "target": action.target},
                       lambda a=action: svc.execute(row.id, plan.plan_id, a.action_id, a.action, a.target, "agent",
                                                    a.idempotency_key),
                       lambda r: f"{r[0].action_id} {r[0].outcome} (simulated)")
        if svc.incident(row.id).status == "VERIFYING":
            self._call(tb, "verify", {"incident": row.id}, lambda: svc.verify(row.id, "agent"),
                       lambda v: f"cause_removed={v.cause_removed}, symptom_resolved={v.symptom_resolved}",
                       allowlisted=False)

    # ── AI ────────────────────────────────────────────────────
    def _analyse(self, row: IncidentRow, data: ScenarioData, attribution, tb: Toolbox) -> None:
        svc = self.svc
        reasoning = self.reasoning or svc.reasoning()
        scripted = getattr(reasoning, "adapter", "") == "fault"
        bundle = build_reasoning_input(row.id, attribution, self._focus(data, attribution), FixtureClock(data).now(),
                                       LADDER)
        ids = known_ids(bundle)
        ai: dict[str, Any] = {"adapter": getattr(reasoning, "adapter", "unknown"), "available": True, "model": None,
                              "output": None, "rejections": [], "attempts": 0, "proposals_held": 0}
        parsed = None
        try:
            while parsed is None:
                ai["attempts"] += 1
                out = self._call(tb, "reasoning.analyse", {"incident": row.id, "attempt": ai["attempts"],
                                                           "evidence": len(bundle.evidence_texts)},
                                 lambda: reasoning.analyse(bundle),
                                 lambda o: f"{o.adapter}{' ' + o.model if o.model else ''} answered"
                                           + (f" ({o.error})" if o.error else ""), allowlisted=False)
                ai.update(adapter=out.adapter, model=out.model)
                rej = tb.budget.tokens(out.tokens)
                if rej:
                    raise StopAgent(rej)
                if out.error:
                    ai["available"] = False
                    row.manual_review = True
                    svc.event(row, "ai_unavailable", "agent", f"{out.error}; input preserved, rules adapter used, "
                              "marked for manual review")
                    break
                rejections = []
                if self._is_proposal(out.raw_text):
                    proposal, rej = screen_proposal(out.raw_text, ids, svc.cfg.agent.tools, tb.budget)
                    if rej:
                        rejections.append(rej)
                    else:
                        ai["proposals_held"] += 1
                        tb.note("reasoning.proposal", f"model proposed {proposal.get('action')} on "
                                f"{proposal.get('target')}: accepted as a dry run only, never executed; a proposal "
                                "needs the safety chain and a human",
                                [GuardrailVerdict(layer="tool", verdict="pass", reason="dry run, allowlisted")])
                else:
                    parsed, rejections = screen_analysis(out.raw_text, ids)
                for r in rejections:
                    ai["rejections"].append({"layer": r.layer, "reason": r.reason, "fault": out.model})
                    if r.layer == "budget":                      # recorded once, by _stopped
                        raise StopAgent(r)
                    svc.event(row, "guardrail_rejected", "agent", f"{r.layer}: {r.reason}"
                              + (f" ({out.model})" if out.model else ""), after=r.as_dict())
                if parsed is None and not scripted:
                    break
        finally:
            row.snapshot["ai"] = ai
            svc.save(row)
        if parsed is None:
            row.manual_review = True
            fallback = RulesReasoning().analyse(bundle)
            parsed, again = screen_analysis(fallback.raw_text, ids)
            ai["fallback"] = "rules"
            for r in again:
                svc.event(row, "guardrail_rejected", "agent", f"{r.layer}: {r.reason} (rules fallback)",
                          after=r.as_dict())
        if parsed is not None:
            ai["output"] = parsed.model_dump(mode="json")
            svc.event(row, "ai_analysis_recorded", "ai", f"intent {parsed.intent.reading}; failure mode "
                      f"{parsed.failure_mode_reading.mode}" + (" (rules fallback)" if ai.get("fallback") else ""))
            if parsed.injection_suspected and parsed.injection_excerpt and not row.snapshot.get("injections"):
                row.snapshot["injections"] = [{"source": "ai reading", "excerpt": parsed.injection_excerpt}]
        row.snapshot["ai"] = ai
        svc.save(row)

    @staticmethod
    def _focus(data: ScenarioData, attribution) -> ScenarioData:
        """What the model sees: every free text (logs, commit messages, change events: where intent and injections
        live) plus the metrics and spans the rules attribution cites (and the spans of those traces). Sending every
        counter and span of a large file is noise, and it overruns a small model's token-per-minute limit."""
        cited = {e.id for e in attribution.evidence}
        traces = {s.trace_id for s in data.spans if s.id in cited}
        return data.model_copy(update={
            "metrics": [m for m in data.metrics if m.id in cited],
            "spans": [s for s in data.spans if s.id in cited or s.trace_id in traces],
        })

    @staticmethod
    def _is_proposal(raw: str) -> bool:
        try:
            obj = json.loads(raw)
        except (TypeError, ValueError):
            return True                     # unparseable: screen_proposal names the output layer, as for analyses
        return isinstance(obj, dict) and "action" in obj

    # ── helpers ───────────────────────────────────────────────
    @staticmethod
    def _texts(data: ScenarioData) -> list[dict[str, str]]:
        texts = [{"id": l.id, "source": f"log {l.id}", "text": l.message} for l in data.logs]
        texts += [{"id": r.id, "source": f"commit {r.commit_sha}", "text": r.message} for r in data.revisions]
        texts += [{"id": s.id, "source": f"span {s.id}", "text": json.dumps(s.attributes, default=str)}
                  for s in data.spans]
        texts += [{"id": c.id, "source": f"{c.source} {c.id}", "text": json.dumps(c.raw, default=str)}
                  for c in data.change_events]
        return texts

    def _attribution_event(self, row: IncidentRow, a) -> None:
        if a.outcome == "attributed":
            cause = f"{a.object_kind}/{a.object_name}"
            if a.fields:
                cause += " " + ", ".join(f"{f.field.rsplit('.', 1)[-1]} {f.previous_value}->{f.current_value}"
                                         for f in a.fields)
            self.svc.event(row, "cause_attributed", "agent", f"{a.mechanism}: {cause}"
                           + (f" ({a.change_event})" if a.change_event else ""))
        else:
            self.svc.event(row, "cause_declined", "agent", f"{a.outcome}: " + ("; ".join(a.missing_evidence)
                                                                                or "a human picks between candidates"))

    def _stopped(self, row: IncidentRow, rejection: Rejection) -> None:
        svc = self.svc
        row.manual_review = True
        svc.save(row)
        svc.event(row, "guardrail_rejected", "agent", f"{rejection.layer}: {rejection.reason}; the agent stopped",
                  after=rejection.as_dict())
        svc.event(row, "incident_escalated", "agent", f"{rejection.layer} guardrail stopped the agent "
                  f"({rejection.reason}); trajectory kept for the human")
        self._park(row)

    def _park(self, row: IncidentRow) -> None:
        """Hand the incident to a human by the nearest allowed transition. An attributed incident stopped by a
        guardrail goes ATTRIBUTED -> PLANNING -> ESCALATED ("budget breach", SCHEMA §2) so it lands as escalated."""
        attribution = row.snapshot.get("attribution") or {}
        if row.status == "ATTRIBUTING" and attribution.get("outcome") == "attributed":
            self.svc.move(row, "ATTRIBUTED")
            self.svc.event(row, "cause_attributed", "agent", f"{attribution.get('mechanism')}: "
                           f"{attribution.get('object_kind')}/{attribution.get('object_name')} "
                           f"({attribution.get('change_event')}); the rules attribution stands, the agent was stopped "
                           "before planning")
            if row.severity:
                self.svc.event(row, "severity_changed", "agent", f"{row.severity}: {row.severity_reason}")
            self.svc.move(row, "PLANNING")
            self.svc.move(row, "ESCALATED")
            return
        for target in ("ESCALATED", "NEEDS_REVIEW"):
            if lifecycle.STATES[row.status].can(target):
                self.svc.move(row, target)
                return
        if row.status == "DETECTED":
            self.svc.move(row, "ATTRIBUTING")
            self.svc.move(row, "NEEDS_REVIEW")

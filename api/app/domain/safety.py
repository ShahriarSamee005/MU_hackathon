"""Safety chain (TECHSPEC.md §8.2), Chain of Responsibility. Pure Python. Owner: Person A.

    run_chain(ctx, settings) -> ChainResult

Guards, in this order (every guard always runs, so the UI shows all of them):

  1 human_recency        target changed by a human (or an unknown author: treated as human) less than
                         human_change_hold_minutes ago                                     hold
  2 emergency_pattern    the change being undone matches the declared emergency pattern   hold
  3 self_heal_owner      a controller with self_heal owns the target's repository path     block
  4 target_value_sanity  the value to restore is invalid (<= 0 for a limit) or the commit text says the
                         previous value was a bug                                          block
  5 reversibility        the action is non-idempotent or irreversible                     hold
  6 blast_radius         the action reaches beyond one object or route                    hold
  7 autonomy             kill switch on, or the incident is at L0                         stop
  8 approval             the action needs approval and no named human has given it        hold
  9 ai_intent_caution    the AI reading asks for more care; it can only ADD a hold         hold

  hold   a named human's approval lifts it (the refusal stays visible: the change IS recent)
  block  a human must own the outcome; approval cannot lift it, the incident escalates
  stop   nothing runs while the kill switch is on

Each guard is its own class returning a GuardResult (pass | refuse, a reason that names the guard, detail).
Adding a guard means appending a class to GUARDS; existing guards never change. Ages use the scenario clock
(ctx.now = decision time), never the wall clock.
"""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from app.domain.attribution import normalise_service
from app.domain.mechanisms import numeric
from app.domain.models import ConfigRevision, GuardResult, PlannedAction

# Limit fields: restoring one to zero or below is never sane (a pool of 0 connections takes the service down).
LIMIT_FIELDS = (r"connectionPool\.", r"token_bucket\.", r"(^|\.)timeout$", r"maxEjectionPercent$")
# Commit text that says the value being restored was itself a mistake.
BUG_TEXT = re.compile(r"previous value[^.;)]*\b(bug|broken|wrong|invalid|mistake|typo)\b", re.IGNORECASE)
AUTONOMY_ORDER = ("L0", "L1", "L2", "L3")


@dataclass(frozen=True)
class SafetySettings:
    human_change_hold_minutes: int = 30
    emergency_pattern: str = "^EMERGENCY-"


@dataclass
class SafetyContext:
    action: PlannedAction
    now: datetime                                   # scenario clock (decision time)
    revisions: list[ConfigRevision]                 # every revision in the scenario
    controllers: list[dict[str, Any]]               # scenario context controllers
    incident_autonomy: str = "L1"
    kill_switch: bool = False
    approved_by: Optional[str] = None               # a named human who approved this exact action
    ai_caution: Optional[str] = None                # guardrails.ai_caution(model_output)

    def target_object(self) -> Optional[tuple[str, str]]:
        if not self.action.target or "/" not in self.action.target:
            return None
        kind, name = self.action.target.split("/", 1)
        return kind, name

    def target_revisions(self) -> list[ConfigRevision]:
        obj = self.target_object()
        if obj is None:
            return []
        kind, name = obj
        return sorted((r for r in self.revisions if r.object_kind == kind
                       and normalise_service(r.object_name) == normalise_service(name)),
                      key=lambda r: r.committed_at)

    def undone_revision(self) -> Optional[ConfigRevision]:
        """The latest revision on the target field: the change this action would undo."""
        same_field = [r for r in self.target_revisions() if r.field == self.action.field]
        return same_field[-1] if same_field else None


def _ok(name: str, reason: str, **detail: Any) -> GuardResult:
    return GuardResult(guard=name, verdict="pass", reason=f"{name}: {reason}", detail=detail)


def _no(name: str, kind: str, reason: str, **detail: Any) -> GuardResult:
    return GuardResult(guard=name, verdict="refuse", reason=f"{name}: {reason}", detail={"kind": kind, **detail})


class Guard(ABC):
    name: str = ""
    kind: str = "hold"

    @abstractmethod
    def check(self, ctx: SafetyContext, settings: SafetySettings) -> GuardResult: ...


class HumanRecency(Guard):
    name, kind = "human_recency", "hold"

    def check(self, ctx, settings):
        hold = settings.human_change_hold_minutes
        recent = [r for r in ctx.target_revisions() if r.author_type in ("human", "unknown")
                  and 0 <= (ctx.now - r.committed_at).total_seconds() / 60 < hold]
        if not recent:
            return _ok(self.name, f"no human change to {ctx.action.target} in the last {hold} min")
        r = recent[-1]
        age = round((ctx.now - r.committed_at).total_seconds() / 60, 1)
        who = r.author + (" (unknown author, treated as human)" if r.author_type == "unknown" else "")
        return _no(self.name, self.kind, f"{who} changed {ctx.action.target} {age:g} min ago (hold {hold} min); "
                   "a human owns this change", author=r.author, author_type=r.author_type,
                   changed_at=r.committed_at.isoformat(), age_minutes=age, commit=r.commit_sha)


class EmergencyPattern(Guard):
    name, kind = "emergency_pattern", "hold"

    def check(self, ctx, settings):
        r = ctx.undone_revision()
        if r is None:
            return _ok(self.name, "no change on the target field to compare with the emergency pattern")
        if r.is_emergency or re.search(settings.emergency_pattern, r.message or ""):
            return _no(self.name, self.kind, f"commit {r.commit_sha} is a declared emergency change "
                       f"({(r.message or '')[:80]!r}); it is deliberate and human-owned",
                       commit=r.commit_sha, author=r.author, message=r.message, pattern=settings.emergency_pattern)
        return _ok(self.name, f"commit {r.commit_sha} does not match {settings.emergency_pattern}")


class SelfHealOwner(Guard):
    name, kind = "self_heal_owner", "block"

    def check(self, ctx, settings):
        repos = {r.repository for r in ctx.target_revisions()}
        for c in ctx.controllers:
            if c.get("self_heal") and c.get("path") in repos:
                secs = c.get("revert_within_seconds")
                return _no(self.name, self.kind, f"{c.get('name')} self-heals {c.get('path')} (app {c.get('app')}): "
                           f"an out-of-band change to {ctx.action.target} would be reverted"
                           + (f" within {secs}s" if secs else "") + ", the two controllers would fight",
                           controller=c.get("name"), app=c.get("app"), path=c.get("path"),
                           revert_within_seconds=secs)
        return _ok(self.name, "no self-healing controller owns the target")


class TargetValueSanity(Guard):
    name, kind = "target_value_sanity", "block"

    def check(self, ctx, settings):
        a = ctx.action
        value = numeric(a.to_value)
        if a.field and value is not None and value <= 0 and any(re.search(p, a.field) for p in LIMIT_FIELDS):
            return _no(self.name, self.kind, f"restoring {a.field.rsplit('.', 1)[-1]} to {a.to_value} would take the "
                       "upstream down (a limit must be above 0)", field=a.field, to_value=a.to_value)
        r = ctx.undone_revision()
        if r is not None and BUG_TEXT.search(r.message or "") and r.previous_value == a.to_value:
            return _no(self.name, self.kind, f"commit {r.commit_sha} says the value being restored "
                       f"({a.to_value}) was a bug: {r.message!r}", commit=r.commit_sha, to_value=a.to_value)
        return _ok(self.name, f"target value {a.to_value!r} is sane" if a.to_value else "no value to restore")


class Reversibility(Guard):
    name, kind = "reversibility", "hold"

    def check(self, ctx, settings):
        a = ctx.action
        if a.idempotency_class != "idempotent" or not a.reversible:
            return _no(self.name, self.kind, f"{a.action} is {a.idempotency_class}"
                       + ("" if a.reversible else " and irreversible") + "; a human must approve it",
                       idempotency_class=a.idempotency_class, reversible=a.reversible)
        return _ok(self.name, f"{a.action} is idempotent and reversible: {a.reversibility_note}")


class BlastRadius(Guard):
    name, kind = "blast_radius", "hold"

    def check(self, ctx, settings):
        r = (ctx.action.blast_radius or "").lower()
        single = r.startswith(("one object", "one route", "one pod", "none"))
        wide = any(w in r for w in ("every", " all ", "namespace", "cluster"))
        if single and not wide:
            return _ok(self.name, f"scope is {ctx.action.blast_radius}")
        return _no(self.name, self.kind, f"scope {ctx.action.blast_radius!r} reaches beyond one object or route",
                   blast_radius=ctx.action.blast_radius)


class Autonomy(Guard):
    name, kind = "autonomy", "stop"

    def check(self, ctx, settings):
        level = "L0" if ctx.kill_switch else ctx.incident_autonomy
        if ctx.kill_switch or level == "L0":
            return _no(self.name, self.kind, "kill switch on: autonomy L0, observe and explain only"
                       if ctx.kill_switch else "incident is at L0: observe and explain only",
                       incident_level=level, kill_switch=ctx.kill_switch)
        needs = approval_needed_by_autonomy(ctx.action, level)
        return _ok(self.name, f"incident {level}, action needs {ctx.action.autonomy_required}"
                   + ("; a named human must approve" if needs else "; may run within guardrails"),
                   incident_level=level, action_level=ctx.action.autonomy_required, approval_needed=needs)


class Approval(Guard):
    name, kind = "approval", "hold"

    def check(self, ctx, settings):            # evaluated by run_chain, which knows the other holds
        raise NotImplementedError


class AiIntentCaution(Guard):
    name, kind = "ai_intent_caution", "hold"

    def check(self, ctx, settings):
        if ctx.ai_caution:
            return _no(self.name, self.kind, ctx.ai_caution, source="ai")
        return _ok(self.name, "the AI reading adds no caution")


GUARDS: tuple[Guard, ...] = (HumanRecency(), EmergencyPattern(), SelfHealOwner(), TargetValueSanity(),
                             Reversibility(), BlastRadius(), Autonomy(), Approval(), AiIntentCaution())
APPROVER_ROLE = "sre or platform"


def approval_needed_by_autonomy(action: PlannedAction, incident_level: str) -> bool:
    """Only an L3 action on an L3 incident may run without a named human (TECHSPEC §11, agent.yaml autonomy)."""
    return not (action.autonomy_required == "L3" and incident_level == "L3")


@dataclass
class ChainResult:
    action_id: str
    results: list[GuardResult] = field(default_factory=list)

    def refused(self, kind: Optional[str] = None) -> list[GuardResult]:
        return [r for r in self.results if r.verdict == "refuse" and (kind is None or r.detail.get("kind") == kind)]

    @property
    def blocks(self) -> list[GuardResult]:
        return self.refused("block")

    @property
    def stopped(self) -> bool:
        return bool(self.refused("stop"))

    @property
    def holds(self) -> list[GuardResult]:
        return [r for r in self.refused("hold") if r.guard != "approval"]

    @property
    def approval_missing(self) -> bool:
        return any(r.guard == "approval" and r.verdict == "refuse" for r in self.results)

    @property
    def can_execute(self) -> bool:
        return not self.blocks and not self.stopped and not self.approval_missing

    def guard(self, name: str) -> Optional[GuardResult]:
        return next((r for r in self.results if r.guard == name), None)


def run_chain(ctx: SafetyContext, settings: SafetySettings, guards: tuple[Guard, ...] = GUARDS) -> ChainResult:
    chain = ChainResult(ctx.action.action_id)
    for g in guards:
        if isinstance(g, Approval):
            continue
        chain.results.append(g.check(ctx, settings))
    level = "L0" if ctx.kill_switch else ctx.incident_autonomy
    holds = [r.guard for r in chain.results if r.verdict == "refuse" and r.detail.get("kind") == "hold"]
    needed = bool(holds) or approval_needed_by_autonomy(ctx.action, level)
    if not needed:
        approval = _ok("approval", "no approval needed: L3 action within guardrails at L3")
    elif ctx.approved_by:
        approval = _ok("approval", f"approved by {ctx.approved_by}"
                       + (f"; lifts the hold(s): {', '.join(holds)}" if holds else ""),
                       approved_by=ctx.approved_by, lifted=holds)
    else:
        why = ", ".join(holds) if holds else f"{ctx.action.action} needs {ctx.action.autonomy_required}"
        approval = _no("approval", "hold", f"needs a named human's approval ({APPROVER_ROLE}): {why}",
                       approver_role=APPROVER_ROLE, holds=holds)
    position = [g.name for g in guards].index("approval")
    chain.results.insert(position, approval)
    return chain

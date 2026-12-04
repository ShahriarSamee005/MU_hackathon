"""Typed agent tools (TECHSPEC.md §11). Owner: Person A.

Each tool is one allowlisted name from agent.yaml `tools` (read / propose / write). The loop calls them only through
Toolbox.call(), which checks the allowlist with Person B's guardrails.check_tool (write tools need dry_run and an
idempotency_key), counts the call against the budget, and records a TrajectoryStep with an argument digest, a result
summary, the guardrail verdicts, the duration and the tokens. Tools return results; they never change incident state
(the loop and the lifecycle do).
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from app.agent.guardrails import BudgetTracker, Rejection, check_tool
from app.domain.models import GuardrailVerdict, TrajectoryStep


@dataclass
class ToolOutcome:
    ok: bool
    result: Any = None
    rejection: Optional[Rejection] = None


@dataclass
class Toolbox:
    incident_id: str
    allowlist: Any
    budget: BudgetTracker
    record: Callable[[TrajectoryStep], None]
    clock: Callable[[], Any]
    step_no: int = 0
    steps: list[TrajectoryStep] = field(default_factory=list)

    def _digest(self, args: dict[str, Any]) -> str:
        return hashlib.sha256(json.dumps(args, sort_keys=True, default=str).encode()).hexdigest()[:16]

    def _write(self, tool: str, args: dict[str, Any], summary: str, verdicts: list[GuardrailVerdict],
               started: float, tokens: Optional[int] = None) -> None:
        self.step_no += 1
        step = TrajectoryStep(step=self.step_no, incident_id=self.incident_id, at=self.clock(), tool=tool,
                              args_digest=self._digest(args), result_summary=summary[:500], guardrail=verdicts,
                              duration_ms=int((time.perf_counter() - started) * 1000), tokens=tokens)
        self.steps.append(step)
        self.record(step)

    def call(self, tool: str, args: dict[str, Any], fn: Callable[[], Any],
             summarise: Callable[[Any], str] = str, *, allowlisted: bool = True) -> ToolOutcome:
        """Run one step. allowlisted=False is for steps that are not tools (the AI call, the safety chain): they are
        recorded and budgeted but not checked against the tool allowlist."""
        started = time.perf_counter()
        verdicts: list[GuardrailVerdict] = []
        for check in (self.budget.step, self.budget.tool_call if allowlisted else (lambda: None)):
            rej = check()
            if rej:
                verdicts.append(GuardrailVerdict(layer=rej.layer, verdict="reject", reason=rej.reason))
                self._write(tool, args, f"stopped: {rej.reason}", verdicts, started)
                return ToolOutcome(False, rejection=rej)
        if allowlisted:
            rej = check_tool(tool, args, self.allowlist)
            if rej:
                verdicts.append(GuardrailVerdict(layer="tool", verdict="reject", reason=rej.reason))
                self._write(tool, args, f"refused: {rej.reason}", verdicts, started)
                return ToolOutcome(False, rejection=rej)
            verdicts.append(GuardrailVerdict(layer="tool", verdict="pass", reason=f"{tool} is allowlisted"))
        result = fn()
        self._write(tool, args, summarise(result), verdicts, started)
        return ToolOutcome(True, result=result)

    def note(self, tool: str, summary: str, verdicts: Optional[list[GuardrailVerdict]] = None,
             tokens: Optional[int] = None) -> None:
        """Record a step that is not a call (e.g. the kill switch stopping the loop)."""
        self._write(tool, {}, summary, verdicts or [], time.perf_counter(), tokens)

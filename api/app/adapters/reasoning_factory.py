"""Reasoning adapter factory (PLAN_PERSON_B B2 step 6). Owner: Person B.

agent.yaml reasoning.adapter picks the adapter: rules | llm | fault. "llm" is wrapped so that ANY Groq failure
(no key, timeout, 429, HTTP error) returns the rules output instead, with RawModelOutput.error set to
"ai_unavailable: <reason>". The pipeline then records ai_unavailable, keeps the input and sets
manual_review (TECHSPEC §12.2). The fallback never raises.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from app.adapters.fault_reasoning import FaultReasoning
from app.adapters.groq_reasoning import GroqReasoning, LlmCache, ReasoningUnavailable
from app.adapters.rules_reasoning import RulesReasoning
from app.domain.models import ReasoningInput
from app.ports import RawModelOutput, Reasoning

__all__ = ["FallbackReasoning", "ReasoningUnavailable", "make_reasoning"]


class FallbackReasoning:
    """LLM first; rules when the LLM is unavailable. `primary` may be None when Groq could not even start."""
    adapter = "llm"

    def __init__(self, primary: Optional[Reasoning], fallback: RulesReasoning, startup_error: Optional[str] = None):
        self.primary, self.fallback, self.startup_error = primary, fallback, startup_error
        self.last_error: Optional[str] = None

    def analyse(self, bundle: ReasoningInput) -> RawModelOutput:
        reason = self.startup_error
        if self.primary is not None:
            try:
                out = self.primary.analyse(bundle)
                if not out.error:
                    self.last_error = None
                    return out
                reason = out.error
            except ReasoningUnavailable as e:
                reason = str(e)
        self.last_error = reason or "unknown"
        rules = self.fallback.analyse(bundle)
        return RawModelOutput(adapter=rules.adapter, raw_text=rules.raw_text, model=None, tokens=0,
                              error=f"ai_unavailable: {self.last_error}")


def make_reasoning(agent_cfg: Any, *, cache: Optional[LlmCache] = None,
                   fault_path: Optional[Path | str] = None) -> Reasoning:
    """agent_cfg is config.AgentConfig (or anything with .reasoning.adapter and .reasoning.llm.timeout_seconds)."""
    name = agent_cfg.reasoning.adapter
    if name == "rules":
        return RulesReasoning()
    if name == "fault":
        return FaultReasoning(fault_path)
    if name == "llm":
        try:
            groq = GroqReasoning.from_env(agent_cfg.reasoning.llm.timeout_seconds, cache)
            return FallbackReasoning(groq, RulesReasoning())
        except ReasoningUnavailable as e:
            return FallbackReasoning(None, RulesReasoning(), startup_error=str(e))
    raise ValueError(f"unknown reasoning adapter {name!r} (rules | llm | fault)")

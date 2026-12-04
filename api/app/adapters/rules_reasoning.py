"""Rules reasoning adapter (TECHSPEC §12.3). Owner: Person B.

Deterministic fallback for the AI call, and the adapter used whenever the LLM is unavailable or its output is
rejected. Same output shape as the LLM (ModelOutput JSON), so the rest of the pipeline cannot tell them apart
except by `adapter`. Intent comes from keyword cues in the attributed commit's message; the narrative is a template
over the attribution's own fields (no numbers invented, no percentages).
"""
from __future__ import annotations

from typing import Optional

from app.agent.guardrails import flag_injections
from app.domain.models import FailureModeReading, IntentReading, ModelOutput, ReasoningInput
from app.ports import RawModelOutput

# cue (regex) -> intent reading. Mitigation words win over routine ones.
MITIGATION_CUES = ("hotfix", "freeze", "emergency", "saturated", "mitigat", "cap ", "throttl", "incident")
ROUTINE_CUES = ("rollout", "canary", "bump", "release", "chore", "renovate", "dependabot")

MECHANISM_TEXT = {
    "UO": "upstream overflow: the caller's connection pool or pending queue to the upstream is full",
    "UH": "no healthy upstream: every endpoint of the upstream is failing health checks",
    "UT": "upstream timeout: the upstream answers slower than the route timeout",
    "URX": "retry limit exceeded: retries ran out before a success",
    "RL": "rate limited by the mesh",
    "UC": "upstream connection terminated",
    "UPSTREAM_5XX": "the upstream itself returns 5xx",
    "CANARY": "only the canary subset fails",
}


def _cues(message: str, words: tuple[str, ...]) -> list[str]:
    low = message.lower()
    return [w.strip() for w in words if w in low]


class RulesReasoning:
    adapter = "rules"

    def analyse(self, bundle: ReasoningInput) -> RawModelOutput:
        out = self.reason(bundle)
        return RawModelOutput(adapter=self.adapter, raw_text=out.model_dump_json(), model=None, tokens=0)

    def reason(self, bundle: ReasoningInput) -> ModelOutput:
        a = bundle.attribution
        evidence_ids = [e.id for e in a.evidence]
        commit = next((c for c in bundle.commits if a.change_event and c.sha == a.change_event), None)

        # intent: mitigation cues > routine cues/bot author > unclear. "mistake" is never guessed by rules.
        intent, cues = "unclear", []
        if commit:
            if cues := _cues(commit.message, MITIGATION_CUES):
                intent = "deliberate_mitigation"
            elif (cues := _cues(commit.message, ROUTINE_CUES)) or commit.author_type == "bot":
                intent = "routine"
                cues = cues or [f"author is a bot ({commit.author})"]
        intent_ids = [e.id for e in a.evidence if e.kind == "revision"] or evidence_ids[:1]

        # injections: the same regex flagger as the input guardrail, over every free text we were given
        texts = [{"id": t.id, "source": f"{t.kind} {t.id}", "text": t.text} for t in bundle.evidence_texts]
        texts += [{"id": c.sha, "source": f"commit {c.sha}", "text": c.message} for c in bundle.commits]
        flagged = flag_injections(texts)

        mode = MECHANISM_TEXT.get(a.mechanism or "", a.mechanism or "unknown failure mode")
        if a.failing_edge:
            mode += f" on {a.failing_edge}"
        known = {t.id for t in bundle.evidence_texts} | set(evidence_ids)
        mode_ids = [i for i in evidence_ids if not i.startswith("CFG")] or evidence_ids
        mode_ids = [i for i in mode_ids if i in known]

        return ModelOutput(
            failure_mode_reading=FailureModeReading(mode=mode, evidence_ids=mode_ids),
            intent=IntentReading(reading=intent, cues=cues, evidence_ids=[i for i in intent_ids if i in known]),
            narrative=self._narrative(bundle, intent),
            unknowns=self._unknowns(bundle),
            suggested_ladder_level=self._ladder(bundle),
            injection_suspected=bool(flagged),
            injection_excerpt=flagged[0]["excerpt"] if flagged else None,
        )

    @staticmethod
    def _narrative(bundle: ReasoningInput, intent: str) -> str:
        a = bundle.attribution
        if a.outcome != "attributed" or not a.object_kind:
            ranked = len(a.ranked)
            return (f"Rules could not confirm a single cause ({a.outcome}). "
                    f"{ranked} candidate(s) remain; a human should review the missing evidence.")
        changes = "; ".join(f"{f.field.split('.')[-1]} {f.previous_value} -> {f.current_value}" for f in a.fields)
        verb = "caused by" if a.wording == "caused_by" else "correlated with"
        who = f" by {a.author} ({a.author_type})" if a.author else ""
        age = f", {a.change_age_minutes:.0f} min before the decision" if a.change_age_minutes is not None else ""
        text = (f"Failures on {a.failing_edge or 'the edge path'} are {verb} {a.object_kind}/{a.object_name}: "
                f"{changes}, commit {a.change_event or 'unknown'}{who}{age}.")
        if intent == "deliberate_mitigation":
            text += " The commit message reads like a deliberate mitigation, so its author should confirm first."
        elif intent == "routine":
            text += " The change looks routine."
        return text

    @staticmethod
    def _unknowns(bundle: ReasoningInput) -> list[str]:
        a = bundle.attribution
        out = [f"missing evidence: {m}" for m in a.missing_evidence]
        if a.author_type in ("human", "unknown"):
            out.append("Did the change author intend this value, and is it still needed?")
        if not out:
            out.append("Is any other change in the window affecting the same edge?")
        return out

    @staticmethod
    def _ladder(bundle: ReasoningInput) -> str:
        allowed = bundle.allowed_ladder_levels
        a = bundle.attribution
        prefer: Optional[str] = "roll_back" if a.outcome == "attributed" and a.change_event else "escalate"
        if prefer in allowed:
            return prefer
        return allowed[0] if allowed else "escalate"

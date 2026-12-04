"""Fault reasoning adapter (TECHSPEC §12.4, scenario R). Owner: Person B.

Replays fixtures/agentic/llm-faults.json -> outputs[] in order, one per call, as the raw model text. Each output
must be rejected by its named guardrail; the platform must never act on them. When the list is used up the
adapter reports an error (it never wraps around: a fault replay is a finite test).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from app.domain.models import ReasoningInput
from app.ports import RawModelOutput

DEFAULT_FAULTS = Path(__file__).resolve().parents[3] / "fixtures" / "agentic" / "llm-faults.json"


class FaultReasoning:
    adapter = "fault"

    def __init__(self, path: Optional[Path | str] = None):
        self.path = Path(path) if path else DEFAULT_FAULTS
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.outputs: list[dict[str, Any]] = list(data["outputs"])
        self.position = 0

    def reset(self) -> None:
        self.position = 0

    @property
    def remaining(self) -> int:
        return len(self.outputs) - self.position

    def next_fault(self) -> Optional[dict[str, Any]]:
        """The fault record the next analyse() call will return (id, fault, expected_guardrail, raw)."""
        return self.outputs[self.position] if self.remaining > 0 else None

    def analyse(self, bundle: ReasoningInput) -> RawModelOutput:
        if self.remaining <= 0:
            return RawModelOutput(adapter=self.adapter, raw_text="", model=None,
                                  error=f"fault outputs exhausted ({len(self.outputs)} replayed)")
        rec = self.outputs[self.position]
        self.position += 1
        # model carries the fault id so the trajectory shows which fault produced this step
        return RawModelOutput(adapter=self.adapter, raw_text=str(rec["raw"]), model=str(rec["id"]), tokens=0)

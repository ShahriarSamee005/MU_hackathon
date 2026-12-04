"""Build the ReasoningInput for the one AI call (TECHSPEC §12.1). Owner: Person B.

Turns ScenarioData records into evidence texts (id, kind, text) and commit infos. Generic: no scenario letters,
ids or names are assumed. Person A's loop can call build_reasoning_input() once attribution exists.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Iterable, Optional

from app.domain.models import (
    Attribution, Candidate, CommitInfo, EvidenceText, ReasoningInput, ScenarioData,
)


def evidence_texts(scenario: ScenarioData) -> list[EvidenceText]:
    out: list[EvidenceText] = []
    for m in scenario.metrics:
        labels = ", ".join(f"{k}={v}" for k, v in sorted(m.labels.items()))
        out.append(EvidenceText(id=m.id, kind="metric", text=f"{m.name}{{{labels}}} = {m.value:g}"))
    for l in scenario.logs:
        extra = " ".join(f"{k}={v}" for k, v in (("response_flags", l.response_flags),
                                                 ("upstream_cluster", l.upstream_cluster)) if v)
        out.append(EvidenceText(id=l.id, kind="log", text=f"[{l.service} {l.level}] {l.message}"
                                + (f" ({extra})" if extra else "")))
    for s in scenario.spans:
        out.append(EvidenceText(id=s.id, kind="span", text=f"{s.service} {s.span_kind} {s.status_code} "
                                + json.dumps(s.attributes, sort_keys=True)))
    for r in scenario.revisions:
        out.append(EvidenceText(id=r.id, kind="revision", text=(
            f"{r.object_kind}/{r.object_name} {r.field}: {r.previous_value} -> {r.current_value}; "
            f"commit {r.commit_sha} by {r.author}; message: {r.message}")))
    for c in scenario.change_events:
        out.append(EvidenceText(id=c.id, kind="change_event",
                                text=f"{c.source}: {c.summary} " + json.dumps(c.raw, sort_keys=True, default=str)))
    return out


def commit_infos(scenario: ScenarioData, now: datetime) -> list[CommitInfo]:
    seen: dict[str, CommitInfo] = {}
    for r in sorted(scenario.revisions, key=lambda r: r.committed_at):
        if r.commit_sha in seen:
            continue
        seen[r.commit_sha] = CommitInfo(sha=r.commit_sha, author=r.author, author_type=r.author_type,
                                        age_minutes=(now - r.committed_at).total_seconds() / 60, message=r.message)
    return list(seen.values())


def known_ids(bundle: ReasoningInput) -> set[str]:
    """Every evidence ID the model may cite: the texts it was given plus the attribution's own evidence."""
    return {t.id for t in bundle.evidence_texts} | {e.id for e in bundle.attribution.evidence}


def build_reasoning_input(incident_id: str, attribution: Attribution, scenario: ScenarioData, now: datetime,
                          allowed_ladder_levels: Iterable[str],
                          candidates: Optional[list[Candidate]] = None) -> ReasoningInput:
    return ReasoningInput(
        incident_id=incident_id,
        attribution=attribution,
        candidates=list(candidates if candidates is not None else attribution.ruled_out + attribution.ranked),
        evidence_texts=evidence_texts(scenario),
        commits=commit_infos(scenario, now),
        allowed_ladder_levels=list(allowed_ladder_levels),
    )

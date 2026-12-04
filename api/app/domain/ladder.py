"""Recovery ladder (TECHSPEC.md §8.1). Pure Python. Owner: Person A.

    build_plan(incident_id, plan_id, attribution, data, autonomy) -> list[PlannedAction]

Ladder, least to most invasive:
    retry_with_backoff -> refresh -> circuit_break -> fall_back -> roll_back -> quarantine -> escalate

What the plan proposes, from the attribution:
  * a configuration cause    one roll_back per changed field, restoring its previous value
                             (a canary cause first proposes fall_back: send the canary's traffic to stable)
  * a crashed pod (UC)       quarantine that pod: take it out of rotation. Never a restart.
  * upstream down (UH)       roll back the latest change on the failing edge's DestinationRule; the safety chain's
                             target_value_sanity guard decides whether the value to restore is sane
  * always, last             escalate to a human
Every action carries idempotency class, reversibility, blast radius, the autonomy level it needs (agent.yaml
autonomy.per_action) and a deterministic idempotency key (SCHEMA §6), so a replay gets the same key.
"Restart the failing service" is never planned.
"""
from __future__ import annotations

from typing import Optional

from app.domain.attribution import normalise_service
from app.domain.models import Attribution, PlannedAction, ScenarioData

LADDER = ("retry_with_backoff", "refresh", "circuit_break", "fall_back", "roll_back", "quarantine", "escalate")
AUTONOMY_ORDER = ("L0", "L1", "L2", "L3")
DEFAULT_AUTONOMY = "L2"         # an action missing from agent.yaml needs a named human's approval


def idempotency_key(incident_id: str, action: str, target: str, field: Optional[str], to_value: Optional[str]) -> str:
    """SCHEMA §6: deterministic, so a replay of the same action gets the same key."""
    return f"{incident_id}:{action}:{target}:{field}:{to_value}"


def _action(incident_id: str, n: int, level: str, action: str, target: str, field: Optional[str],
            to_value: Optional[str], autonomy: dict[str, str], *, idem: str = "idempotent", reversible: bool = True,
            note: str, radius: str) -> PlannedAction:
    required = "L0" if level == "escalate" else autonomy.get(action, DEFAULT_AUTONOMY)
    return PlannedAction(
        action_id=f"ACT-{n:02d}", ladder_level=level, action=action, target=target, field=field, to_value=to_value,
        idempotency_class=idem, reversible=reversible, reversibility_note=note, blast_radius=radius,
        autonomy_required=required, requires_approval=(level != "escalate" and required != "L3"),
        idempotency_key=idempotency_key(incident_id, action, target, field, to_value))


def build_plan(incident_id: str, attribution: Attribution, data: ScenarioData,
               autonomy: dict[str, str], exclude_keys: frozenset[str] = frozenset()) -> list[PlannedAction]:
    """The ladder plan for an attributed incident, ordered least to most invasive. exclude_keys drops actions
    already executed (a re-plan after a failed verification never repeats an applied action)."""
    steps: list[tuple[str, str, str, Optional[str], Optional[str], dict]] = []
    ident = f"{attribution.object_kind}/{attribution.object_name}" if attribution.object_kind else None

    if attribution.mechanism == "CANARY":
        route = next((r.get("route") for r in data.context.get("active_canary_routes", [])
                      if isinstance(r, dict) and r.get("route")), None)
        if route:
            steps.append(("fall_back", "shift_canary_weight", route, "canary.weight_percent", "0",
                          dict(note="setting the weight back to its previous value restores the canary",
                               radius=f"one route: {route}")))
    if attribution.fields and ident:
        for f in attribution.fields:
            steps.append(("roll_back", "roll_back", ident, f.field, f.previous_value,
                          dict(note=f"re-applying {f.current_value!r} undoes it; the prior history is kept",
                               radius=f"one object: {ident}")))
    elif attribution.object_kind == "Pod" and attribution.object_name:
        steps.append(("quarantine", "quarantine", ident, None, "out_of_rotation",
                      dict(note="putting the pod back into rotation undoes it", radius=f"one pod: {ident}")))
    elif attribution.object_kind == "Deployment" and attribution.mechanism == "UH":
        latest = _latest_on_edge_rule(data, attribution)
        if latest is not None:
            target = f"{latest.object_kind}/{latest.object_name}"
            steps.append(("roll_back", "roll_back", target, latest.field, latest.previous_value,
                          dict(note=f"re-applying {latest.current_value!r} undoes it", radius=f"one object: {target}")))

    out: list[PlannedAction] = []
    for level, action, target, field_, value, extra in sorted(steps, key=lambda s: LADDER.index(s[0])):
        if idempotency_key(incident_id, action, target, field_, value) in exclude_keys:
            continue
        out.append(_action(incident_id, len(out) + 1, level, action, target, field_, value, autonomy, **extra))
    out.append(_action(incident_id, len(out) + 1, "escalate", "escalate", "on-call human", None, None, autonomy,
                       note="handing over changes nothing in the system", radius="none"))
    return out


def _latest_on_edge_rule(data: ScenarioData, attribution: Attribution):
    callee = attribution.failing_edge.split("->", 1)[1].strip() if attribution.failing_edge and "->" in attribution.failing_edge else None
    candidates = [r for r in data.revisions if r.object_kind == "DestinationRule"
                  and normalise_service(r.object_name) == normalise_service(callee)]
    return max(candidates, key=lambda r: r.committed_at) if candidates else None


def remediation_actions(plan: list[PlannedAction]) -> list[PlannedAction]:
    """The actions that change something (everything except the escalate rung)."""
    return [a for a in plan if a.ladder_level != "escalate"]

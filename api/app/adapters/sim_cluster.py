"""Simulated cluster (TECHSPEC.md §9). Implements ports.Remediation. Every result is labelled simulated.
Owner: Person A.

There is no real cluster. The simulation starts from the scenario (live values = the latest revision of each
object field, overridden by any earlier remediation recorded in the scenario context) and replays the actions
already executed (read back from the actions table), so its state survives an API restart.

Behaviour
  * roll_back / fall_back set the field's live value. If a controller with self_heal owns the object's repository,
    Git re-applies the old value within revert_within_seconds: the change does not stick (a flap). The safety chain
    refuses this case before it ever gets here.
  * quarantine takes a pod out of rotation.
  * observe_after recomputes Observe on the post-action state:
      - a limit restored to <= 0 takes the upstream fully down: every request fails (scenario H);
      - the attributed cause removed (every attributed field back at its previous value, or the attributed pod
        quarantined) and the mechanism is a CAUSE: the failures it explained stop;
      - the mechanism is an AMPLIFIER (retries): removing it does not stop the upstream's own errors, so the
        symptom persists;
      - otherwise nothing changes.
"""
from __future__ import annotations

from typing import Any, Optional

from app.domain.attribution import normalise_service
from app.domain.mechanisms import MECHANISMS, numeric
from app.domain.models import ActionRecord, Attribution, ObserveResult, PlannedAction, ScenarioData
from app.domain.safety import LIMIT_FIELDS
from app.domain.slo import ObserveSettings, recompute
from app.ports import ActionResult

import re


class SimCluster:
    def __init__(self, data: ScenarioData, settings: ObserveSettings, attribution: Attribution,
                 executed: Optional[list[ActionRecord]] = None):
        self.data, self.settings, self.attribution = data, settings, attribution
        self.live: dict[tuple[str, str], str] = {}
        for r in sorted(data.revisions, key=lambda r: r.committed_at):
            self.live[(f"{r.object_kind}/{normalise_service(r.object_name)}", r.field)] = r.current_value
        attempt = data.context.get("remediation_attempt")
        if isinstance(attempt, dict) and attempt.get("target") and attempt.get("applied_value") is not None:
            kind, _, name = str(attempt["target"]).partition("/")
            for (obj, fld) in list(self.live):
                if obj == f"{kind}/{normalise_service(name)}":
                    self.live[(obj, fld)] = str(attempt["applied_value"])
        self.quarantined: set[str] = set()
        self.flapping: set[tuple[str, str]] = set()
        for rec in executed or []:
            self._replay(rec)

    # ── helpers ───────────────────────────────────────────────
    @staticmethod
    def _key(target: str, field: Optional[str]) -> tuple[str, str]:
        kind, _, name = target.partition("/")
        return f"{kind}/{normalise_service(name)}", field or ""

    def _self_heal(self, target: str) -> Optional[dict[str, Any]]:
        kind, _, name = target.partition("/")
        repos = {r.repository for r in self.data.revisions
                 if r.object_kind == kind and normalise_service(r.object_name) == normalise_service(name)}
        return next((c for c in self.data.context.get("controllers", [])
                     if c.get("self_heal") and c.get("path") in repos), None)

    def _replay(self, rec: ActionRecord) -> None:
        if rec.outcome != "applied":
            return
        after = rec.after or {}
        if after.get("quarantined"):
            self.quarantined.add(str(after["quarantined"]))
        if after.get("target") and "value" in after and not after.get("reverted_by"):
            self.live[self._key(after["target"], after.get("field"))] = str(after["value"])
        if after.get("reverted_by"):
            self.flapping.add(self._key(after["target"], after.get("field")))

    def value(self, target: str, field: Optional[str]) -> Optional[str]:
        return self.live.get(self._key(target, field))

    # ── Remediation port ──────────────────────────────────────
    def apply(self, action: PlannedAction, dry_run: bool) -> ActionResult:
        if action.ladder_level == "escalate":
            return ActionResult(applied=False, before={}, after={}, dry_run=dry_run, note="escalation changes nothing")
        if action.action == "quarantine":
            before = {"target": action.target, "in_rotation": action.target not in self.quarantined}
            after = {"target": action.target, "in_rotation": False, "quarantined": action.target}
            if not dry_run:
                self.quarantined.add(action.target)
            return ActionResult(applied=not dry_run, before=before, after=after, dry_run=dry_run,
                                note="simulated: pod taken out of rotation")
        key = self._key(action.target, action.field)
        before = {"target": action.target, "field": action.field, "value": self.live.get(key)}
        after = {"target": action.target, "field": action.field, "value": action.to_value}
        controller = self._self_heal(action.target)
        if dry_run:
            return ActionResult(applied=False, before=before, after=after, dry_run=True, note="simulated dry run")
        if controller:
            secs = controller.get("revert_within_seconds")
            after.update(reverted_by=controller.get("name"), reverted_within_seconds=secs, value=before["value"])
            self.flapping.add(key)
            return ActionResult(applied=True, before=before, after=after,
                                note=f"simulated: {controller.get('name')} self-heal re-applied Git within {secs}s; "
                                     "the change did not stick (flap)")
        self.live[key] = str(action.to_value)
        return ActionResult(applied=True, before=before, after=after, note="simulated")

    def observe_after(self, action: Optional[PlannedAction] = None) -> ObserveResult:
        return recompute(self._post_state(), self.settings)

    def cause_removed(self) -> bool:
        a = self.attribution
        if a.object_kind == "Pod" and a.object_name:
            return f"Pod/{a.object_name}" in self.quarantined
        if a.fields and a.object_kind:
            target = f"{a.object_kind}/{a.object_name}"
            return all(self.value(target, f.field) == f.previous_value and self._key(target, f.field) not in self.flapping
                       for f in a.fields)
        return False

    def _down(self) -> bool:
        for (obj, fld), value in self.live.items():
            v = numeric(value)
            if v is not None and v <= 0 and any(re.search(p, fld) for p in LIMIT_FIELDS):
                return True
        return False

    def _post_state(self) -> ScenarioData:
        down = self._down()
        mech = MECHANISMS.get(self.attribution.mechanism or "")
        fixed = not down and self.cause_removed() and mech is not None and mech.role == "cause"
        if not self.data.requests:                                  # counters only (advanced files)
            return self.data.model_copy(update={"metrics": self._post_counters(down, fixed)})
        reqs = self.data.requests
        if down:
            reqs = [r if r.outcome == "error" else r.model_copy(update={"outcome": "error"}) for r in reqs]
        elif fixed:
            reqs = [r.model_copy(update={"outcome": "success"}) if r.outcome == "error" else r for r in reqs]
        return self.data.model_copy(update={"requests": reqs})

    def _post_counters(self, down: bool, fixed: bool):
        """Same rule on mesh request counters: the failed upstream calls stop (fixed) or every request fails (down)."""
        from app.domain.slo import MESH_COUNTER
        metrics = list(self.data.metrics)
        if not (down or fixed):
            return metrics
        out, moved = [], 0.0
        for m in metrics:
            if m.name != MESH_COUNTER or "pod" in m.labels or "route" in m.labels:
                out.append(m)
                continue
            code = str(m.labels.get("response_code", ""))
            reporter = m.labels.get("reporter")
            if fixed and reporter in ("source", "waypoint") and code.startswith("5"):
                moved += m.value
                out.append(m.model_copy(update={"value": 0.0}))
            elif down and reporter == "destination" and code.startswith("2"):
                moved += m.value
                out.append(m.model_copy(update={"value": 0.0}))
            else:
                out.append(m)
        target = next((i for i, m in enumerate(out) if m.name == MESH_COUNTER and m.labels.get("reporter") ==
                       "destination" and str(m.labels.get("response_code", "")).startswith("5" if down else "2")
                       and "pod" not in m.labels and "route" not in m.labels), None)
        if target is not None:
            out[target] = out[target].model_copy(update={"value": out[target].value + moved})
        return out

"""Rebuild the UI mocks from the API's own samples and fixtures. Owner: Person B.

    cd api && .venv/Scripts/python ../web/mocks/sync_mocks.py      (Windows)
    cd api && .venv/bin/python ../web/mocks/sync_mocks.py          (macOS/Linux)

Run it whenever api/samples/*.json change, so the mocks never drift from what the API returns.
  incident_<S>.json  = api/samples/incident_<S>.json as-is; ai is filled from api/samples/ai_<S>.json
                       (a real, guardrail-checked Groq output) when that file exists, otherwise left null
  incidents.json     = the GET /incidents list built from those incidents
  evidence.json      = {scenario_id: {evidence_id: record}}: ids repeat across scenarios (CFG-014 is in A and G)

Decide stand-in (UI development only): while a sample has no plan (A3 not merged yet), MOCK_DECIDE below adds a
hand-written plan + guard results in SCHEMA shape, with the outcome PRD §7 expects (A held, F held twice, G refused
by self_heal_owner, H refused by target_value_sanity). As soon as A's samples carry a real plan, it is used instead.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
API = REPO / "api"
sys.path.insert(0, str(API))

from app.adapters.fixture_telemetry import FixtureTelemetry  # noqa: E402
from app.config import load_config, observe_settings  # noqa: E402

SAMPLES = API / "samples"
MOCKS = Path(__file__).resolve().parent


GUARDS = ("human_recency", "emergency_pattern", "self_heal_owner", "target_value_sanity", "reversibility",
          "blast_radius", "autonomy", "approval")                       # TECHSPEC §8.2 order
PASS_REASON = {
    "human_recency": "no human change inside the 30 min hold", "emergency_pattern": "commit message does not match ^EMERGENCY-",
    "self_heal_owner": "no self-heal controller owns this path", "target_value_sanity": "value to restore is valid",
    "reversibility": "idempotent and reversible", "blast_radius": "1 object", "autonomy": "within the incident's level",
    "approval": "approval recorded",
}
ROLLBACK_L2 = {"autonomy": ("roll_back needs L2; incident is at L1", {"required": "L2", "current": "L1"}),
               "approval": ("roll_back requires approval; none recorded", {"approver_role": "sre"})}

# scenario -> (status, field, to_value, commit, refusals {guard: (reason, detail)})
MOCK_DECIDE = {
    "A": ("AWAITING_APPROVAL", "trafficPolicy.connectionPool.tcp.maxConnections", "200", "a41f9c2", {
        "human_recency": ("farhana.akter changed this 10 min ago (hold 30 min)",
                          {"author": "farhana.akter@kolapata.example", "age_minutes": 10.0, "hold_minutes": 30}),
        **ROLLBACK_L2}),
    "F": ("AWAITING_APPROVAL", "trafficPolicy.connectionPool.tcp.maxConnections", "200", "f3e8d21", {
        "human_recency": ("tanvir.ahmed changed this 22 min ago (hold 30 min)",
                          {"author": "tanvir.ahmed@kolapata.example", "age_minutes": 22.0, "hold_minutes": 30}),
        "emergency_pattern": ("commit f3e8d21 message matches ^EMERGENCY-", {"commit": "f3e8d21"}),
        **ROLLBACK_L2}),
    "G": ("ESCALATED", "trafficPolicy.connectionPool.tcp.maxConnections", "200", "a41f9c2", {
        "self_heal_owner": ("argocd (self_heal: true) owns infra/mesh; it re-applied this path 6 times",
                            {"controller": "argocd", "path": "infra/mesh", "self_heal_syncs": 6}),
        **ROLLBACK_L2}),
    "H": ("ESCALATED", "trafficPolicy.connectionPool.tcp.maxConnections", "0", "b7a6c90", {
        "target_value_sanity": ("value to restore is 0: a connection limit must be > 0 (prior revision is also broken)",
                                {"to_value": "0"}),
        **ROLLBACK_L2}),
}


def mock_decide(inc: dict) -> None:
    spec = MOCK_DECIDE.get(inc["scenario_id"])
    if inc.get("plan") is not None or spec is None:
        return
    status, field, to_value, commit, refusals = spec
    n = inc["id"].split("-")[-1]
    target = "DestinationRule/ledger-service"
    action_id = f"ACT-{n}-1"
    escalated = status == "ESCALATED"
    inc["status"] = status
    inc["plan"] = {
        "plan_id": f"PLAN-{n}", "incident_id": inc["id"],
        "actions": [{
            "action_id": action_id, "ladder_level": "roll_back", "action": "roll_back", "target": target,
            "field": field, "to_value": to_value, "idempotency_class": "idempotent", "reversible": True,
            "reversibility_note": f"revert of {commit}; re-apply {commit} to undo", "blast_radius": "1 object",
            "autonomy_required": "L2", "requires_approval": True,
            "idempotency_key": f"{inc['id']}:roll_back:{target}:{field}:{to_value}",
        }],
        "guard_results": {action_id: [
            {"guard": g, "verdict": "refuse" if g in refusals else "pass",
             "reason": refusals[g][0] if g in refusals else PASS_REASON[g],
             "detail": refusals[g][1] if g in refusals else {}} for g in GUARDS]},
        "status": "escalated" if escalated else "awaiting_approval", "edited_by": None, "edit_note": None,
    }
    at = inc["decision_time"]
    inc["history"] += [
        {"event_type": "plan_proposed", "actor": "pipeline", "at": at, "note": f"roll_back {target} -> {to_value}"},
        {"event_type": "incident_escalated" if escalated else "approval_requested", "actor": "pipeline", "at": at,
         "note": "; ".join(f"{g}: {r[0]}" for g, r in refusals.items() if g not in ROLLBACK_L2)},
    ]


def write(name: str, obj) -> None:
    (MOCKS / name).write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    cfg = load_config()
    service = observe_settings(cfg).service      # the edge-path service slo.yaml observes
    incidents, evidence = [], {}
    for path in sorted(SAMPLES.glob("incident_*.json")):
        inc = json.loads(path.read_text(encoding="utf-8"))
        sid = inc["scenario_id"]
        ai_path = SAMPLES / f"ai_{sid}.json"
        if inc.get("ai") is None and ai_path.exists():
            inc["ai"] = {"adapter": "llm", "available": True,
                         "output": json.loads(ai_path.read_text(encoding="utf-8")), "rejections": []}
        mock_decide(inc)
        write(f"incident_{sid}.json", inc)

        attr = inc.get("attribution") or {}
        incidents.append({
            "id": inc["id"], "scenario_id": sid, "status": inc["status"], "severity": inc.get("severity"),
            "service": service, "failing_edge": attr.get("failing_edge"),
            "burn": inc["observe"]["burn"]["short_burn"], "budget_consumed_pct": inc["budget"]["consumed_pct"],
            "created_at": inc["decision_time"], "updated_at": inc["decision_time"],
        })

        data = FixtureTelemetry(REPO / "fixtures", inc["reading"], cfg.slo.safety.bot_authors_pattern).load(sid)
        records = [*data.metrics, *data.logs, *data.spans, *data.revisions, *data.change_events]
        evidence[sid] = {r.id: r.model_dump(mode="json") for r in records}

    write("incidents.json", incidents)
    write("evidence.json", evidence)
    print(f"mocks: {len(incidents)} incidents ({', '.join(i['scenario_id'] for i in incidents)}), "
          f"{sum(map(len, evidence.values()))} evidence records")


if __name__ == "__main__":
    main()

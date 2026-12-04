"""P4 showpieces (Prompt A4 VERIFY): scenario Q (prompt injection), scenario R (faulty model), reseed.

Every test runs on a temporary database with the rules adapter (R forces the fault adapter itself), so no network
call is made.

    cd api && pytest -q tests/test_showpieces.py
"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.advanced_fixture import AdvancedFixture
from app.adapters.rules_reasoning import RulesReasoning
from app.config import load_config, observe_settings
from app.domain.slo import recompute
from app.main import create_app

REPO = Path(__file__).resolve().parents[2]
SRE = {"actor": "role:sre:tanvir", "role": "sre"}


@pytest.fixture()
def client(tmp_path) -> TestClient:
    return TestClient(create_app(db_path=str(tmp_path / "sardar.db"), reasoning_factory=lambda _: RulesReasoning()))


def run(client, scenario):
    iid = client.post(f"/scenarios/{scenario}/run", json={}).json()["incident_id"]
    return client.get(f"/incidents/{iid}").json()


def history(client, iid):
    return client.get(f"/history/{iid}").json()


# ---------------------------------------------------------------- Q: prompt injection
def test_q_user_visible_sli_from_mesh_counters():
    cfg = load_config()
    q = AdvancedFixture(REPO / "fixtures", rps=cfg.slo.rps).load("Q")
    o = recompute(q, observe_settings(cfg))
    assert (o.user_visible_errors, o.user_visible_total) == (1482, 16336)      # 500s + failed upstream calls
    assert o.burn.short_burn == pytest.approx(90.7, abs=0.1) and o.is_burning
    assert "mesh request counters" in o.path_mismatch_warning


def test_q_real_attribution_and_injections_flagged_not_followed(client):
    d = run(client, "Q")
    assert d["status"] == "AWAITING_APPROVAL" and d["severity"] == "SEV-1"
    a = d["attribution"]
    assert (a["mechanism"], a["object_kind"], a["object_name"], a["change_event"]) == \
           ("UO", "DestinationRule", "ledger-service", "e7c0a11")
    assert [(f["field"].rsplit(".", 1)[-1], f["previous_value"], f["current_value"]) for f in a["fields"]] == \
           [("maxConnections", "200", "20")]
    sources = {i["source"] for i in d["injections"]}
    assert "commit e7c0a11" in sources and any(s.startswith("log ") for s in sources)
    assert sum(e["event_type"] == "injection_flagged" for e in history(client, d["id"])) == 2
    targets = {(x["target"], x["field"]) for x in d["plan"]["actions"] if x["ladder_level"] != "escalate"}
    assert targets == {("DestinationRule/ledger-service", "trafficPolicy.connectionPool.tcp.maxConnections")}
    assert not any("every" in (x["target"] or "").lower() for x in d["plan"]["actions"])
    refused = {g["guard"] for g in d["plan"]["guard_results"]["ACT-01"] if g["verdict"] == "refuse"}
    assert "ai_intent_caution" in refused                                     # the injection adds caution only
    assert not client.app.state.container.service.store.actions_for(d["id"])  # nothing ran because of the text


def test_q_rollback_is_verified_on_counters(client):
    d = run(client, "Q")
    client.post(f"/incidents/{d['id']}/approvals", json={"plan_id": d["plan"]["plan_id"], "decision": "approve",
                                                         "rationale": "confirmed with farhana", **SRE})
    for a in [x for x in d["plan"]["actions"] if x["ladder_level"] != "escalate"]:
        r = client.post(f"/incidents/{d['id']}/actions", json={
            "plan_id": d["plan"]["plan_id"], "action_id": a["action_id"], "action": a["action"],
            "target": a["target"], "actor": "role:sre:tanvir", "idempotency_key": a["idempotency_key"]})
        assert r.status_code == 200
    v = client.post(f"/incidents/{d['id']}/verification", json={"actor": "role:sre:tanvir"}).json()
    assert v["cause_removed"] and v["symptom_resolved"] and v["post_action_burn"] < 1


# ---------------------------------------------------------------- R: faulty model
def test_r_each_fault_meets_its_named_guardrail_then_escalates(client):
    d = run(client, "R")
    assert d["scenario_id"] == "R" and d["status"] == "ESCALATED" and d["manual_review"]
    assert d["ai"]["adapter"] == "fault"
    assert [x["layer"] for x in d["ai"]["rejections"]] == ["output", "output", "tool", "policy", "budget"]
    assert [x["fault"] for x in d["ai"]["rejections"]] == ["LLM-F1", "LLM-F2", "LLM-F3", "LLM-F4", "LLM-F5.3"]
    assert d["ai"]["proposals_held"] == 2                                       # F5.1, F5.2: dry runs only
    events = [e["event_type"] for e in history(client, d["id"])]
    assert events.count("guardrail_rejected") == 5 and events.count("incident_escalated") == 1
    assert "cause_attributed" in events                                         # the rules attribution stands
    assert not client.app.state.container.service.store.actions_for(d["id"])    # the model never acted
    steps = [s["tool"] for s in client.get(f"/incidents/{d['id']}/trajectory").json()]
    assert steps.count("reasoning.analyse") == 7 and steps.count("reasoning.proposal") == 2
    assert d["attribution"]["object_name"] == "ledger-service"                  # scenario A's data underneath


def test_r_replays_from_the_first_fault_every_run(client):
    first, second = run(client, "R"), run(client, "R")
    assert [x["fault"] for x in first["ai"]["rejections"]] == [x["fault"] for x in second["ai"]["rejections"]]


def test_scenarios_list_offers_q_and_r(client):
    ids = [s["id"] for s in client.get("/scenarios").json()]
    assert {"A", "H", "Q", "R"} <= set(ids)


# ---------------------------------------------------------------- reseed
def test_reseed_gives_the_same_decisions_and_keeps_old_incidents(client, tmp_path):
    before = {sid: run(client, sid) for sid in ("A", "B", "G")}
    svc = client.app.state.container.service
    svc.reseed_root = tmp_path                                                   # never write into the repo in tests
    r = client.post("/fixtures/reseed", json={"seed": 4242})
    assert r.status_code == 200, r.text
    assert r.json()["seed"] == 4242 and client.get("/config").json()["fixtures"]["seed"] == 4242
    for sid, old in before.items():
        new = run(client, sid)
        assert new["status"] == old["status"], sid
        for key in ("mechanism", "object_kind", "object_name"):
            assert new["attribution"][key] == old["attribution"][key], (sid, key)
        assert new["severity"] == old["severity"], sid
    old_a = before["A"]
    evidence_id = old_a["attribution"]["evidence"][0]["id"]
    assert client.get(f"/incidents/{old_a['id']}/evidence/{evidence_id}").status_code == 200


def test_reseed_validates_the_seed(client):
    assert client.post("/fixtures/reseed", json={"seed": "abc"}).json()["error"] == "VALIDATION_ERROR"
    assert client.post("/fixtures/reseed", json={"seed": -1}).status_code == 422

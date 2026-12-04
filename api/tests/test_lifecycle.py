"""Lifecycle, safety chain, execution, verification, closure and the API (Prompt A3 VERIFY).

Assertions are made on the events table (the append-only history), not only on the status. Every test builds an app
on a temporary database with the rules reasoning adapter, so no network call is ever made.

    cd api && pytest -q tests/test_lifecycle.py
"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.rules_reasoning import RulesReasoning
from app.domain import lifecycle
from app.main import create_app

SRE = {"actor": "role:sre:tanvir", "role": "sre"}


def make_client(db: Path) -> TestClient:
    return TestClient(create_app(db_path=str(db), reasoning_factory=lambda _: RulesReasoning()))


@pytest.fixture()
def db(tmp_path) -> Path:
    return tmp_path / "sardar.db"


@pytest.fixture()
def client(db) -> TestClient:
    return make_client(db)


def run(client: TestClient, scenario: str, reading: str = "corrected") -> dict:
    r = client.post(f"/scenarios/{scenario}/run", json={"reading": reading})
    assert r.status_code == 200, r.text
    return client.get(f"/incidents/{r.json()['incident_id']}").json()


def events(client: TestClient, incident_id: str) -> list[dict]:
    return client.get(f"/history/{incident_id}").json()


def types(client: TestClient, incident_id: str) -> list[str]:
    return [e["event_type"] for e in events(client, incident_id)]


def store(client: TestClient):
    return client.app.state.container.service.store


def refused(detail: dict, action_id: str) -> dict[str, dict]:
    return {g["guard"]: g for g in detail["plan"]["guard_results"][action_id] if g["verdict"] == "refuse"}


def approve(client, d, **extra):
    body = {"plan_id": d["plan"]["plan_id"], "decision": "approve", "rationale": "checked with the author", **SRE,
            **extra}
    return client.post(f"/incidents/{d['id']}/approvals", json=body)


def execute(client, d, action, actor="role:sre:tanvir"):
    return client.post(f"/incidents/{d['id']}/actions", json={
        "plan_id": d["plan"]["plan_id"], "action_id": action["action_id"], "action": action["action"],
        "target": action["target"], "actor": actor, "idempotency_key": action["idempotency_key"]})


def work(d) -> list[dict]:
    return [a for a in d["plan"]["actions"] if a["ladder_level"] != "escalate"]


# ---------------------------------------------------------------- scenario A end to end
def test_a_held_approve_execute_verify_close(client):
    d = run(client, "A")
    assert d["status"] == "AWAITING_APPROVAL" and d["severity"] == "SEV-1"
    hold = refused(d, "ACT-01")["human_recency"]
    assert hold["detail"]["author"] == "farhana.akter@kolapata.example"
    assert hold["detail"]["age_minutes"] == pytest.approx(10.0)
    assert "approval_requested" in types(client, d["id"])

    r = approve(client, d)
    assert r.status_code == 200 and r.json()["status"] == "EXECUTING"
    approval = next(g for g in r.json()["plan"]["guard_results"]["ACT-01"] if g["guard"] == "approval")
    assert approval["verdict"] == "pass" and "role:sre:tanvir" in approval["reason"]

    for action in work(d):
        r = execute(client, d, action)
        assert r.status_code == 200 and r.json()["replayed"] is False and r.json()["simulated"] is True
    first = store(client).action_by_key(work(d)[0]["idempotency_key"])
    assert (first.before["value"], first.after["value"]) == ("20", "200")
    assert client.get(f"/incidents/{d['id']}").json()["status"] == "VERIFYING"

    v = client.post(f"/incidents/{d['id']}/verification", json={"actor": "role:sre:tanvir"}).json()
    assert v["cause_removed"] is True and v["symptom_resolved"] is True and v["post_action_burn"] < 1

    r = client.post(f"/incidents/{d['id']}/closure", json={**SRE, "note": "pool restored"})
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "RESOLVED" and done["budget"]["consumed"] == 4260
    assert done["budget"]["consumed_pct"] == pytest.approx(1.64, abs=0.01)

    history = types(client, d["id"])
    for expected in ("incident_detected", "indicator_computed", "cause_attributed", "severity_changed",
                     "plan_proposed", "approval_requested", "approval_recorded", "action_executed",
                     "recovery_verified", "incident_resolved"):
        assert expected in history, expected
    assert history.count("action_executed") == 2
    assert store(client).get_incident(d["id"]).budget_consumed == 4260          # persisted on the incidents row


# ---------------------------------------------------------------- F, G, H
def test_f_human_recency_and_emergency_both_hold(client):
    d = run(client, "F")
    assert d["status"] == "AWAITING_APPROVAL"
    holds = refused(d, "ACT-01")
    assert {"human_recency", "emergency_pattern"} <= set(holds)
    assert holds["human_recency"]["detail"]["author"] == "tanvir.ahmed@kolapata.example"
    assert holds["human_recency"]["detail"]["age_minutes"] == pytest.approx(22.0)
    assert not store(client).actions_for(d["id"])                               # proposed, not executed


def test_g_recency_passes_self_heal_refuses_escalated(client):
    d = run(client, "G")
    assert d["status"] == "ESCALATED"
    guards = {g["guard"]: g for g in d["plan"]["guard_results"]["ACT-01"]}
    assert guards["human_recency"]["verdict"] == "pass"                         # 34 min > 30 min hold
    assert guards["self_heal_owner"]["verdict"] == "refuse"
    assert guards["self_heal_owner"]["detail"]["controller"] == "argocd"
    history = types(client, d["id"])
    assert "action_refused" in history and history.count("incident_escalated") == 1
    r = approve(client, d)                                                       # nothing to approve any more
    assert r.status_code == 409 and r.json()["error"] == "INVALID_TRANSITION"


def test_h_escalates_once_and_stays_readable(client):
    d = run(client, "H")
    assert d["status"] == "ESCALATED"
    assert "target_value_sanity" in refused(d, "ACT-01")
    assert types(client, d["id"]).count("incident_escalated") == 1               # no loop
    assert not store(client).actions_for(d["id"])
    assert client.get("/health").status_code == 200
    assert client.get(f"/incidents/{d['id']}").status_code == 200
    bundle = next(e for e in events(client, d["id"]) if e["event_type"] == "incident_escalated")["after"]
    assert bundle["attribution"]["mechanism"] == "UH" and bundle["evidence"]


def test_d_cause_removed_symptom_persists_escalates_without_looping(client):
    d = run(client, "D")
    approve(client, d)
    for action in work(d):
        assert execute(client, d, action).status_code == 200
    v = client.post(f"/incidents/{d['id']}/verification", json={"actor": "role:sre:tanvir"}).json()
    assert v["cause_removed"] is True and v["symptom_resolved"] is False        # retries were an amplifier
    after = client.get(f"/incidents/{d['id']}").json()
    assert after["status"] == "ESCALATED"
    history = types(client, d["id"])
    assert history.count("verification_failed") == 1 and history.count("incident_escalated") == 1


# ---------------------------------------------------------------- replay, refusals, codes
def test_same_action_twice_one_effect_two_records(client):
    d = run(client, "A")
    approve(client, d)
    action = work(d)[0]
    first, second = execute(client, d, action), execute(client, d, action)
    assert first.status_code == second.status_code == 200
    assert second.json()["replayed"] is True
    assert second.json()["executed_at"] == first.json()["executed_at"]
    rows = [a for a in store(client).actions_for(d["id"]) if a.idempotency_key == action["idempotency_key"]]
    assert len(rows) == 1
    history = types(client, d["id"])
    assert history.count("action_executed") == 1 and history.count("action_replayed") == 1
    for a in work(d)[1:]:
        execute(client, d, a)
    late = execute(client, d, action)                                            # incident has moved on: still 200
    assert late.status_code == 200 and late.json()["replayed"] is True


def test_unapproved_action_by_auto_agent_is_refused(client):
    d = run(client, "A")
    r = execute(client, d, work(d)[0], actor="auto-agent")
    assert r.status_code == 409 and r.json()["error"] == "APPROVAL_MISSING"
    body = r.json()["detail"]
    assert body["approver_role"] and body["author"] == "farhana.akter@kolapata.example" and body["age_minutes"] == 10
    assert client.get(f"/incidents/{d['id']}").json()["status"] == "AWAITING_APPROVAL"   # state unchanged
    assert "action_refused" in types(client, d["id"])
    assert not store(client).actions_for(d["id"])


def test_closure_before_verification_is_refused(client):
    d = run(client, "A")
    r = client.post(f"/incidents/{d['id']}/closure", json={**SRE, "note": "too early"})
    assert r.status_code == 409 and r.json()["error"] == "NO_VERIFICATION"
    assert "closure_refused" in types(client, d["id"])
    assert client.get(f"/incidents/{d['id']}").json()["status"] == "AWAITING_APPROVAL"


def test_error_codes_are_distinct(client):
    d = run(client, "A")
    r = client.post("/incidents/INC-9999/closure", json={**SRE})
    assert r.status_code == 404 and r.json()["error"] == "NOT_FOUND" and r.json()["detail"]["id"] == "INC-9999"
    r = client.post(f"/incidents/{d['id']}/actions", json={"plan_id": d["plan"]["plan_id"]})
    assert r.status_code == 422 and r.json()["error"] == "VALIDATION_ERROR" and "action_id" in r.json()["detail"]["fields"]
    r = approve(client, d, actor="role:manager:rina", role="manager")
    assert r.status_code == 403 and r.json()["error"] == "FORBIDDEN" and r.json()["detail"]["required_role"]
    r = client.post(f"/incidents/{d['id']}/verification", json={"actor": "role:sre:tanvir"})
    assert r.status_code == 409 and r.json()["error"] == "INVALID_TRANSITION"
    assert r.json()["detail"]["current_status"] == "AWAITING_APPROVAL"
    wrong = dict(work(d)[0], idempotency_key="made-up")
    r = execute(client, d, wrong)
    assert r.status_code == 422 and "idempotency_key" in r.json()["detail"]["fields"]


def test_no_page_scenarios_keep_attribution_and_severity(client):
    for sid in ("B", "C", "E"):
        d = run(client, sid)
        assert d["status"] == "NO_PAGE" and d["severity"] == "SEV-2" and d["attribution"]["outcome"] == "attributed"
        assert d["plan"] is None and "no_page_recorded" in types(client, d["id"])


# ---------------------------------------------------------------- agent loop: trajectory, kill switch
def test_trajectory_records_each_typed_step(client):
    d = run(client, "A")
    steps = client.get(f"/incidents/{d['id']}/trajectory").json()
    assert [s["tool"] for s in steps] == ["query_metrics", "query_logs", "list_changes", "propose_attribution",
                                          "reasoning.analyse", "propose_plan", "safety_chain"]
    assert all(s["args_digest"] and s["result_summary"] for s in steps)
    assert any(g["layer"] == "tool" and g["verdict"] == "pass" for g in steps[0]["guardrail"])


def test_kill_switch_stops_the_agent_and_refuses_execution(client):
    d = run(client, "A")
    approve(client, d)
    assert client.post("/agent/kill-switch", json={"on": True, "actor": "role:sre:tanvir"}).json() == {"on": True}
    r = execute(client, d, work(d)[0])
    assert r.status_code == 403 and r.json()["detail"]["guard"] == "autonomy"
    stopped = run(client, "A")
    assert stopped["status"] == "DETECTED" and stopped["autonomy_level"] == "L0"
    steps = client.get(f"/incidents/{stopped['id']}/trajectory").json()
    assert steps[-1]["tool"] == "kill_switch"
    client.post("/agent/kill-switch", json={"on": False, "actor": "role:sre:tanvir"})
    assert execute(client, d, work(d)[0]).status_code == 200


# ---------------------------------------------------------------- restart
def test_restart_keeps_incident_history_and_budget(db):
    first = make_client(db)
    d = run(first, "A")
    approve(first, d)
    for action in work(d):
        execute(first, d, action)
    first.post(f"/incidents/{d['id']}/verification", json={"actor": "role:sre:tanvir"})
    first.post(f"/incidents/{d['id']}/closure", json={**SRE})
    before = first.get(f"/incidents/{d['id']}").json()
    store(first).close()

    second = make_client(db)                                                     # a new process on the same file
    after = second.get(f"/incidents/{d['id']}").json()
    assert after["status"] == "RESOLVED" and after["budget"] == before["budget"]
    assert [e["event_type"] for e in after["history"]] == [e["event_type"] for e in before["history"]]
    assert len(after["actions"]) == 2


# ---------------------------------------------------------------- lifecycle and guards, directly
def test_lifecycle_table():
    assert lifecycle.transition("VERIFYING", "RESOLVED") == "RESOLVED"
    with pytest.raises(lifecycle.InvalidTransition):
        lifecycle.transition("AWAITING_APPROVAL", "RESOLVED")
    with pytest.raises(lifecycle.InvalidTransition):
        lifecycle.transition("NO_PAGE", "ATTRIBUTING")
    assert lifecycle.STATES["NO_PAGE"].terminal
    assert set(lifecycle.STATES["VERIFYING"].exits) == {"RESOLVED", "PLANNING", "ESCALATED"}


def test_unknown_author_counts_as_human_and_ai_only_adds_caution():
    from datetime import timedelta

    from app.adapters.fixture_telemetry import FixtureTelemetry
    from app.domain.models import PlannedAction
    from app.domain.safety import SafetyContext, SafetySettings, run_chain

    data = FixtureTelemetry(Path(__file__).resolve().parents[2] / "fixtures", "corrected").load("G")
    revs = [r.model_copy(update={"author_type": "unknown", "committed_at": data.decision_time - timedelta(minutes=5)})
            for r in data.revisions]
    action = PlannedAction(action_id="ACT-01", ladder_level="roll_back", action="roll_back",
                           target="DestinationRule/ledger-service", field=revs[0].field, to_value="200",
                           idempotency_class="idempotent", reversible=True, reversibility_note="", blast_radius=
                           "one object: DestinationRule/ledger-service", autonomy_required="L2",
                           requires_approval=True, idempotency_key="k")
    chain = run_chain(SafetyContext(action, data.decision_time, revs, [], "L1"), SafetySettings())
    assert chain.guard("human_recency").verdict == "refuse"
    assert "unknown author" in chain.guard("human_recency").reason
    calm = run_chain(SafetyContext(action, data.decision_time, data.revisions, [], "L3"), SafetySettings())
    careful = run_chain(SafetyContext(action, data.decision_time, data.revisions, [], "L3",
                                      ai_caution="AI reading: intent deliberate_mitigation"), SafetySettings())
    assert calm.guard("ai_intent_caution").verdict == "pass"
    assert careful.guard("ai_intent_caution").verdict == "refuse" and careful.approval_missing
    assert len(careful.refused()) >= len(calm.refused())                         # caution never removes a hold

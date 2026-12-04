"""HTTP routes, SCHEMA.md §4.1. The driving side of the IncidentCommand port. Owner: Person A.

Routes stay thin: they validate the body shape (missing or invalid fields -> 422 VALIDATION_ERROR), call the
service, and shape the answer. The service owns the rest of the validation order (identifiers -> idempotency ->
approval/authorisation -> state) and every state change.

POST /scenarios/{id}/run creates the incident (DETECTED) and answers at once; the agent loop runs as a background
task and the UI polls GET /incidents/{id}.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RunBody(_Body):
    reading: Optional[str] = None


class AttributionBody(_Body):
    decision: str
    correction: Optional[dict[str, Any]] = None
    actor: str = Field(min_length=1)
    role: str = Field(min_length=1)
    rationale: Optional[str] = None


class PatchBody(_Body):
    severity: Optional[str] = None
    status: Optional[str] = None
    reason: Optional[str] = None
    actor: str = Field(min_length=1)
    role: str = Field(min_length=1)


class PlanBody(_Body):
    edit: Optional[list[dict[str, Any]]] = None
    actor: str = Field(min_length=1)
    role: str = Field(min_length=1)
    note: Optional[str] = None


class ApprovalBody(_Body):
    plan_id: str = Field(min_length=1)
    action_id: Optional[str] = None
    decision: str = Field(min_length=1)
    actor: str = Field(min_length=1)
    role: str = Field(min_length=1)
    rationale: Optional[str] = None


class ActionBody(_Body):
    plan_id: str = Field(min_length=1)
    action_id: str = Field(min_length=1)
    action: str = Field(min_length=1)
    target: str = Field(min_length=1)
    actor: str = Field(min_length=1)
    idempotency_key: str = Field(min_length=1)


class ActorBody(_Body):
    actor: str = Field(min_length=1)


class ClosureBody(_Body):
    actor: str = Field(min_length=1)
    role: str = Field(min_length=1)
    note: Optional[str] = None


class ReopenBody(_Body):
    actor: str = Field(min_length=1)
    role: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class ReseedBody(_Body):
    seed: int


class KillSwitchBody(_Body):
    on: bool
    actor: str = Field(min_length=1)


def router() -> APIRouter:
    r = APIRouter()

    def svc(request: Request):
        return request.app.state.container.service

    @r.get("/health")
    def health(request: Request) -> dict[str, Any]:
        s = svc(request)
        db_ok = s.store.ping()
        ai = s.ai_status()
        return {"api": "ok", "db": "ok" if db_ok else "down", "ai": ai,
                "mode": "normal" if db_ok and ai["available"] else "degraded"}

    @r.get("/scenarios")
    def scenarios(request: Request) -> list[dict[str, Any]]:
        return svc(request).scenarios()

    @r.post("/scenarios/{scenario_id}/run")
    def run(scenario_id: str, request: Request, background: BackgroundTasks,
            body: Optional[RunBody] = None) -> dict[str, str]:
        container = request.app.state.container
        row, data, reasoning = container.service.start_run(scenario_id, body.reading if body else None)
        background.add_task(container.loop.run, row.id, data, reasoning)
        return {"incident_id": row.id}

    @r.post("/fixtures/reseed")
    def reseed(body: ReseedBody, request: Request) -> dict[str, Any]:
        return svc(request).reseed(body.seed)

    @r.get("/config")
    def get_config(request: Request) -> dict[str, Any]:
        return svc(request).config_view()

    @r.put("/config")
    def put_config(patch: dict[str, Any], request: Request) -> dict[str, Any]:
        return svc(request).update_config(patch)

    @r.get("/services")
    def services(request: Request) -> list[dict[str, Any]]:
        s = svc(request)
        listing = s.telemetry(s.cfg.slo.reading).scenarios()
        if not listing:
            return []
        ctx = s.load_scenario(listing[0].id, s.cfg.slo.reading).context
        return [{"id": x.get("id"), "owner": x.get("owner"), "edge_path": bool(x.get("edge_path"))}
                for x in ctx.get("services", [])]

    @r.get("/slo")
    def slo(request: Request) -> list[dict[str, Any]]:
        s = svc(request)
        cfg = s.cfg.slo
        return [{"service": name, "objective": x.objective, "window_days": x.window_days, "measured_at": x.measured_at,
                 "exclusions": [{"id": e.id, "enabled": e.enabled, "match": e.match} for e in cfg.exclusions],
                 "tiers": [{"tier": t.tier, "long": t.long, "short": t.short, "factor": t.factor}
                           for t in cfg.burn_rate_ladder],
                 "long_window_assumption": cfg.long_window_assumption} for name, x in cfg.services.items()]

    @r.get("/incidents")
    def incidents(request: Request, status: Optional[str] = None, severity: Optional[str] = None) -> list[dict]:
        s = svc(request)
        return [s.summary(row) for row in s.store.list_incidents(status, severity)]

    @r.get("/incidents/{incident_id}")
    def incident(incident_id: str, request: Request) -> dict[str, Any]:
        return svc(request).detail(incident_id)

    @r.get("/incidents/{incident_id}/evidence/{evidence_id}")
    def evidence(incident_id: str, evidence_id: str, request: Request) -> dict[str, Any]:
        return svc(request).evidence(incident_id, evidence_id)

    @r.post("/incidents/{incident_id}/attribution")
    def attribution(incident_id: str, body: AttributionBody, request: Request) -> dict[str, Any]:
        s = svc(request)
        s.attribution_decision(incident_id, body.decision, body.correction, body.actor, body.role, body.rationale)
        return s.detail(incident_id)

    @r.patch("/incidents/{incident_id}")
    def patch(incident_id: str, body: PatchBody, request: Request) -> dict[str, Any]:
        s = svc(request)
        s.patch(incident_id, body.severity, body.status, body.reason, body.actor, body.role)
        return s.detail(incident_id)

    @r.post("/incidents/{incident_id}/plans")
    def plans(incident_id: str, body: PlanBody, request: Request) -> dict[str, Any]:
        return svc(request).plans(incident_id, body.edit, body.actor, body.role, body.note).model_dump(mode="json")

    @r.post("/incidents/{incident_id}/approvals")
    def approvals(incident_id: str, body: ApprovalBody, request: Request) -> dict[str, Any]:
        s = svc(request)
        s.approve(incident_id, body.plan_id, body.action_id, body.decision, body.actor, body.role, body.rationale)
        return s.detail(incident_id)

    @r.post("/incidents/{incident_id}/actions")
    def actions(incident_id: str, body: ActionBody, request: Request):
        record, replayed = svc(request).execute(incident_id, body.plan_id, body.action_id, body.action, body.target,
                                                body.actor, body.idempotency_key)
        return JSONResponse(status_code=200, content={**record.model_dump(mode="json"), "replayed": replayed})

    @r.post("/incidents/{incident_id}/verification")
    def verification(incident_id: str, body: ActorBody, request: Request) -> dict[str, Any]:
        return svc(request).verify(incident_id, body.actor).model_dump(mode="json")

    @r.post("/incidents/{incident_id}/closure")
    def closure(incident_id: str, body: ClosureBody, request: Request) -> dict[str, Any]:
        s = svc(request)
        s.close(incident_id, body.actor, body.role, body.note)
        return s.detail(incident_id)

    @r.post("/incidents/{incident_id}/reopen")
    def reopen(incident_id: str, body: ReopenBody, request: Request) -> dict[str, Any]:
        s = svc(request)
        s.reopen(incident_id, body.actor, body.role, body.reason)
        return s.detail(incident_id)

    @r.get("/incidents/{incident_id}/trajectory")
    def trajectory(incident_id: str, request: Request) -> list[dict[str, Any]]:
        s = svc(request)
        s.incident(incident_id)
        return [t.model_dump(mode="json") for t in s.store.trajectory(incident_id)]

    @r.get("/history/{entity_id}")
    def history(entity_id: str, request: Request) -> list[dict[str, Any]]:
        return svc(request).history(entity_id)

    @r.post("/agent/kill-switch")
    def kill_switch(body: KillSwitchBody, request: Request) -> dict[str, bool]:
        return svc(request).set_kill_switch(body.on, body.actor)

    return r

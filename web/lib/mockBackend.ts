// In-memory stand-in for A's lifecycle endpoints, used ONLY in mock mode (NEXT_PUBLIC_DATA_SOURCE != "api").
// It lets the Decide / Act / History UI be built and clicked through before A3 is merged. It follows the
// SCHEMA.md §2 transitions and the §4.3 error codes; it is NOT the safety logic: A's API is the authority.
// Validation order (SCHEMA §4.3): fields → identifiers → idempotency → approval/authorisation → state.
import { ApiError } from "./api";
import type {
  ActionRecord,
  ConfigPatch,
  ConfigUpdate,
  ConfigView,
  HistoryEvent,
  IncidentDetail,
  IncidentStatus,
  IncidentSummary,
  RemediationPlan,
  TrajectoryStep,
  Verification,
} from "./types";
import configSeed from "@/mocks/config.json";
import incidentA from "@/mocks/incident_A.json";
import incidentB from "@/mocks/incident_B.json";
import incidentE from "@/mocks/incident_E.json";
import incidentF from "@/mocks/incident_F.json";
import incidentG from "@/mocks/incident_G.json";
import incidentH from "@/mocks/incident_H.json";
import incidentList from "@/mocks/incidents.json";

const SEED: IncidentDetail[] = [incidentA, incidentB, incidentE, incidentF, incidentG, incidentH].map(
  (i) => i as unknown as IncidentDetail,
);
const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v)) as T;

const store = new Map<string, IncidentDetail>(SEED.map((i) => [i.id, clone(i)]));
const summaries = new Map<string, IncidentSummary>((incidentList as IncidentSummary[]).map((s) => [s.id, { ...s }]));
// Config is held in memory like the API does; mock mode cannot recompute burn (that is the API's domain code).
let config: ConfigView = clone(configSeed as unknown as ConfigView);

function notFound(what: string, id: string): never {
  throw new ApiError(404, "NOT_FOUND", `Unknown ${what} ${id}`, { id });
}
function invalid(inc: IncidentDetail, attempted: string): never {
  throw new ApiError(409, "INVALID_TRANSITION", `Cannot ${attempted} from ${inc.status}`, {
    current_status: inc.status,
    attempted,
  });
}
function need(body: Record<string, unknown>, ...fields: string[]): void {
  const missing = fields.filter((f) => body[f] === undefined || body[f] === null || body[f] === "");
  if (missing.length) throw new ApiError(422, "VALIDATION_ERROR", `Missing ${missing.join(", ")}`, { fields: missing });
}

/** only sre or platform may approve or close (A's P3 API) */
function approver(role: unknown): void {
  if (role !== "sre" && role !== "platform") {
    throw new ApiError(403, "FORBIDDEN", `Role ${String(role)} may not do this`, { required_role: "sre or platform", role });
  }
}

function get(id: string): IncidentDetail {
  return store.get(id) ?? notFound("incident", id);
}

/** mock clock: scenario time, one minute per human step after the decision time */
function nextAt(inc: IncidentDetail): string {
  const last = inc.history.at(-1)?.at ?? inc.decision_time;
  const t = new Date(new Date(last).getTime() + 60_000);
  return t.toISOString();
}
function event(inc: IncidentDetail, e: Omit<HistoryEvent, "at">): void {
  inc.history.push({ ...e, at: nextAt(inc) });
}
function setStatus(inc: IncidentDetail, status: IncidentStatus): void {
  inc.status = status;
  const s = summaries.get(inc.id);
  if (s) summaries.set(inc.id, { ...s, status, updated_at: nextAt(inc) });
}
function plan(inc: IncidentDetail, planId: string): RemediationPlan {
  if (!inc.plan || inc.plan.plan_id !== planId) notFound("plan", planId);
  return inc.plan;
}

export const mockBackend = {
  config: async (): Promise<ConfigView> => clone(config),

  putConfig: async (patch: ConfigPatch): Promise<ConfigUpdate> => {
    const next = clone(config);
    if (patch.objective !== undefined) {
      if (!(patch.objective > 0 && patch.objective < 1)) {
        throw new ApiError(422, "VALIDATION_ERROR", "objective must be between 0 and 1", { fields: ["objective"] });
      }
      for (const svc of Object.values(next.slo.services)) svc.objective = patch.objective;
    }
    if (patch.reading) next.slo.reading = patch.reading;
    if (patch.long_window_assumption) next.slo.long_window_assumption = patch.long_window_assumption;
    for (const e of patch.exclusions ?? []) {
      const rule = next.slo.exclusions.find((r) => r.id === e.id);
      if (rule) rule.enabled = e.enabled;
    }
    if (patch.reasoning_adapter) next.agent.reasoning.adapter = patch.reasoning_adapter;
    if (patch.autonomy) next.agent.autonomy.default = patch.autonomy;
    if (patch.kill_switch !== undefined) next.agent.kill_switch = patch.kill_switch;
    config = next;
    return { config: clone(config), recompute: [] };
  },

  killSwitch: async (on: boolean): Promise<{ on: boolean }> => {
    config = { ...config, agent: { ...config.agent, kill_switch: on } };
    return { on };
  },

  /** the agent loop's steps only exist when A's API ran the pipeline */
  trajectory: async (id: string): Promise<TrajectoryStep[]> => {
    get(id);
    return [];
  },

  incidents: async (): Promise<IncidentSummary[]> => [...summaries.values()].map((s) => ({ ...s })),
  incident: async (id: string): Promise<IncidentDetail> => clone(get(id)),

  /** "run" = reset that scenario's incident to its pipeline result */
  runScenario: async (scenarioId: string): Promise<{ incident_id: string }> => {
    const seed = SEED.find((i) => i.scenario_id === scenarioId);
    if (!seed) notFound("scenario sample", scenarioId);
    store.set(seed.id, clone(seed));
    const s = (incidentList as IncidentSummary[]).find((x) => x.id === seed.id);
    if (s) summaries.set(seed.id, { ...s });
    return { incident_id: seed.id };
  },

  approval: async (id: string, body: Record<string, unknown>): Promise<IncidentDetail> => {
    need(body, "plan_id", "decision", "actor", "role", "rationale");
    const inc = get(id);
    const p = plan(inc, String(body.plan_id));
    // no action_id = the whole plan (A's P3 API)
    const ids = body.action_id ? [String(body.action_id)] : p.actions.map((a) => a.action_id);
    for (const a of ids) if (!p.guard_results[a]) notFound("action", a);
    approver(body.role);
    if (inc.status !== "AWAITING_APPROVAL") invalid(inc, `${body.decision}`);
    if (body.decision === "approve") {
      for (const a of ids) {
        const g = p.guard_results[a].find((x) => x.guard === "approval");
        if (g) Object.assign(g, { verdict: "pass", reason: `approved by ${body.actor}; lifts the hold(s)`, detail: { kind: "hold" } });
      }
      p.status = "approved";
      setStatus(inc, "EXECUTING");
    } else if (body.decision === "reject") {
      p.status = "rejected";
      setStatus(inc, "NEEDS_REVIEW");
    } else {
      p.status = "escalated";
      setStatus(inc, "ESCALATED");
    }
    event(inc, {
      event_type: "approval_recorded",
      actor: String(body.actor),
      note: `${body.decision} ${body.action_id ? `action ${body.action_id}` : `plan ${p.plan_id}`}: ${body.rationale}`,
    });
    return clone(inc);
  },

  plan: async (id: string, body: Record<string, unknown>): Promise<RemediationPlan> => {
    need(body, "actor", "role", "note");
    const inc = get(id);
    if (!inc.plan) notFound("plan for incident", id);
    if (inc.status !== "AWAITING_APPROVAL") invalid(inc, "edit plan");
    const edits = (body.edit ?? []) as { action_id: string; to_value: string | null }[];
    for (const e of edits) {
      const a = inc.plan.actions.find((x) => x.action_id === e.action_id) ?? notFound("action", e.action_id);
      const before = a.to_value;
      a.to_value = e.to_value;
      a.idempotency_key = `${inc.id}:${a.action}:${a.target}:${a.field}:${a.to_value}`;
      event(inc, {
        event_type: "correction_recorded",
        actor: String(body.actor),
        note: `plan edited: ${body.note}`,
        before_json: JSON.stringify({ to_value: before }),
        after_json: JSON.stringify({ to_value: a.to_value }),
      });
    }
    inc.plan.edited_by = String(body.actor);
    inc.plan.edit_note = String(body.note);
    return clone(inc.plan);
  },

  action: async (id: string, body: Record<string, unknown>): Promise<ActionRecord> => {
    need(body, "plan_id", "action_id", "action", "target", "actor", "idempotency_key");
    const inc = get(id);
    const p = plan(inc, String(body.plan_id));
    const a = p.actions.find((x) => x.action_id === body.action_id) ?? notFound("action", String(body.action_id));
    if (a.idempotency_key !== body.idempotency_key) {
      throw new ApiError(422, "VALIDATION_ERROR", "idempotency_key does not match the plan's key for this action", {
        fields: ["idempotency_key"],
        expected: a.idempotency_key,
      });
    }
    // idempotency before state: a replay is a 200 with the stored record, whatever the status now
    const done = inc.actions.find((r) => r.idempotency_key === body.idempotency_key);
    if (done) {
      event(inc, { event_type: "action_replayed", actor: String(body.actor), note: `same key ${done.idempotency_key}: no second effect` });
      return { ...clone(done), replayed: true };
    }
    if (inc.status === "AWAITING_APPROVAL") {
      throw new ApiError(409, "APPROVAL_MISSING", `${a.action} needs approval before it runs`, {
        approver_role: "sre",
        current_status: inc.status,
      });
    }
    if (inc.status !== "EXECUTING") invalid(inc, "execute");
    const rec: ActionRecord = {
      action_id: a.action_id,
      plan_id: p.plan_id,
      incident_id: inc.id,
      idempotency_key: a.idempotency_key,
      actor: String(body.actor),
      executed_at: nextAt(inc),
      before: { [a.field ?? "value"]: inc.attribution?.fields.find((f) => f.field === a.field)?.current_value ?? null },
      after: { [a.field ?? "value"]: a.to_value },
      outcome: "applied",
      simulated: true,
    };
    inc.actions.push(rec);
    event(inc, {
      event_type: "action_executed",
      actor: rec.actor,
      note: `${a.action} ${a.target} (simulated)`,
      before_json: JSON.stringify(rec.before),
      after_json: JSON.stringify(rec.after),
    });
    const keys = new Set(inc.actions.map((r) => r.idempotency_key));
    if (p.actions.every((x) => keys.has(x.idempotency_key))) {
      p.status = "executed";
      setStatus(inc, "VERIFYING");
    }
    return clone(rec);
  },

  verify: async (id: string, actor: string): Promise<Verification> => {
    const inc = get(id);
    if (inc.status !== "VERIFYING") invalid(inc, "verify");
    const v: Verification = {
      cause_removed: true,
      symptom_resolved: true,
      post_action_burn: 0.3,
      note: "mock: target field back at the restored value; post-action burn below 1x",
      verified_at: nextAt(inc),
    };
    inc.verification = v;
    event(inc, { event_type: "recovery_verified", actor, note: "cause removed, symptom resolved" });
    return clone(v);
  },

  close: async (id: string, body: { actor: string; role: string; note: string }): Promise<IncidentDetail> => {
    const inc = get(id);
    approver(body.role);
    const v = inc.verification;
    if (!v || !v.cause_removed || !v.symptom_resolved) {
      event(inc, { event_type: "closure_refused", actor: body.actor, note: "no recovered verification" });
      throw new ApiError(409, "NO_VERIFICATION", "Cannot close: no recovered verification yet", {
        current_status: inc.status,
      });
    }
    if (inc.status !== "VERIFYING") invalid(inc, "close");
    setStatus(inc, "RESOLVED");
    event(inc, { event_type: "incident_resolved", actor: body.actor, note: body.note || "closed after verification" });
    return clone(inc);
  },
};

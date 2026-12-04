// Typed fetch client for the Sardar API (SCHEMA.md §4).
// Base URL from NEXT_PUBLIC_API_URL, default http://localhost:8000.
import type {
  ActionRecord,
  ApiErrorBody,
  ApiErrorCode,
  Health,
  HistoryEvent,
  IncidentDetail,
  IncidentSummary,
  Reading,
  RemediationPlan,
  ScenarioSummary,
  TrajectoryStep,
  Verification,
} from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");

/** Error from the API ({error, message, detail}) or from the network (status 0). */
export class ApiError extends Error {
  readonly status: number;
  readonly code: ApiErrorCode | "NETWORK_ERROR" | "UNKNOWN_ERROR" | string;
  readonly detail: Record<string, unknown>;

  constructor(status: number, code: ApiError["code"], message: string, detail: Record<string, unknown> = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

function isErrorBody(v: unknown): v is ApiErrorBody {
  return (
    typeof v === "object" &&
    v !== null &&
    typeof (v as ApiErrorBody).error === "string" &&
    typeof (v as ApiErrorBody).message === "string"
  );
}

export async function request<T>(method: string, path: string, body?: unknown, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      method,
      headers: {
        Accept: "application/json",
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...init?.headers,
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
      cache: "no-store",
    });
  } catch (e) {
    throw new ApiError(0, "NETWORK_ERROR", `API unreachable at ${API_URL}`, {
      cause: e instanceof Error ? e.message : String(e),
    });
  }

  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!res.ok) {
    if (isErrorBody(data)) {
      throw new ApiError(res.status, data.error, data.message, data.detail ?? {});
    }
    // FastAPI default 422 body is {detail: [...]}; keep it visible.
    throw new ApiError(res.status, "UNKNOWN_ERROR", `HTTP ${res.status} ${res.statusText}`, {
      body: data,
    });
  }
  return data as T;
}

const enc = encodeURIComponent;

export const api = {
  health: () => request<Health>("GET", "/health"),
  scenarios: () => request<ScenarioSummary[]>("GET", "/scenarios"),
  runScenario: (id: string, reading?: Reading) =>
    request<{ incident_id: string }>("POST", `/scenarios/${enc(id)}/run`, reading ? { reading } : {}),
  reseed: (seed: number) => request<{ fixtures_dir: string; seed: number }>("POST", "/fixtures/reseed", { seed }),
  getConfig: () => request<{ slo: Record<string, unknown>; agent: Record<string, unknown> }>("GET", "/config"),
  putConfig: (patch: Record<string, unknown>) => request<Record<string, unknown>>("PUT", "/config", patch),

  incidents: (filter: { status?: string; severity?: string } = {}) => {
    const qs = new URLSearchParams(Object.entries(filter).filter(([, v]) => v) as [string, string][]);
    return request<IncidentSummary[]>("GET", `/incidents${qs.size ? `?${qs}` : ""}`);
  },
  incident: (id: string) => request<IncidentDetail>("GET", `/incidents/${enc(id)}`),
  evidence: (id: string, evidenceId: string) =>
    request<Record<string, unknown>>("GET", `/incidents/${enc(id)}/evidence/${enc(evidenceId)}`),
  trajectory: (id: string) => request<TrajectoryStep[]>("GET", `/incidents/${enc(id)}/trajectory`),
  history: (entityId: string) => request<HistoryEvent[]>("GET", `/history/${enc(entityId)}`),

  attribution: (id: string, body: Record<string, unknown>) =>
    request<IncidentDetail>("POST", `/incidents/${enc(id)}/attribution`, body),
  patchIncident: (id: string, body: Record<string, unknown>) =>
    request<IncidentDetail>("PATCH", `/incidents/${enc(id)}`, body),
  plan: (id: string, body: Record<string, unknown>) =>
    request<RemediationPlan>("POST", `/incidents/${enc(id)}/plans`, body),
  approval: (id: string, body: Record<string, unknown>) =>
    request<IncidentDetail>("POST", `/incidents/${enc(id)}/approvals`, body),
  action: (id: string, body: Record<string, unknown>) =>
    request<ActionRecord>("POST", `/incidents/${enc(id)}/actions`, body),
  verify: (id: string, actor: string) =>
    request<Verification>("POST", `/incidents/${enc(id)}/verification`, { actor }),
  close: (id: string, body: { actor: string; role: string; note: string }) =>
    request<IncidentDetail>("POST", `/incidents/${enc(id)}/closure`, body),
  reopen: (id: string, body: { actor: string; role: string; reason: string }) =>
    request<IncidentDetail>("POST", `/incidents/${enc(id)}/reopen`, body),
  killSwitch: (on: boolean, actor: string) => request<{ on: boolean }>("POST", "/agent/kill-switch", { on, actor }),
};

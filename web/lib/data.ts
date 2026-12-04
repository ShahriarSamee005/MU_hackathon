// Data sources for the UI. Mocks follow SCHEMA.md §4.2 exactly, so swapping to the API is one flag.
// The mocks are generated from api/samples by web/mocks/sync_mocks.py: rerun it when the samples change.
// In mock mode the write endpoints go to lib/mockBackend.ts (in memory); with NEXT_PUBLIC_DATA_SOURCE=api
// every read and write goes to A's API.
import { api, ApiError } from "./api";
import { USE_MOCKS } from "./config";
import { mockBackend } from "./mockBackend";
import type { ConfigView, IncidentDetail, IncidentSummary, TrajectoryStep } from "./types";
import evidenceByScenario from "@/mocks/evidence.json";

// evidence ids repeat across scenarios (the same CFG id can appear in two), so look up within the incident's scenario
const mockEvidence = evidenceByScenario as unknown as Record<string, Record<string, Record<string, unknown>>>;

export async function getIncidents(): Promise<IncidentSummary[]> {
  return USE_MOCKS ? mockBackend.incidents() : api.incidents();
}

export async function getIncident(id: string): Promise<IncidentDetail> {
  return USE_MOCKS ? mockBackend.incident(id) : api.incident(id);
}

export async function getEvidence(incidentId: string, evidenceId: string): Promise<Record<string, unknown>> {
  if (!USE_MOCKS) return api.evidence(incidentId, evidenceId);
  const inc = await mockBackend.incident(incidentId);
  const rec = mockEvidence[inc.scenario_id]?.[evidenceId];
  if (!rec) throw new ApiError(404, "NOT_FOUND", `Unknown evidence ${evidenceId}`, { id: evidenceId });
  return rec;
}

export const getHealth = () => api.health();

export async function getConfig(): Promise<ConfigView> {
  return USE_MOCKS ? mockBackend.config() : api.getConfig();
}

export async function getTrajectory(incidentId: string): Promise<TrajectoryStep[]> {
  return USE_MOCKS ? mockBackend.trajectory(incidentId) : api.trajectory(incidentId);
}

/** Write endpoints (SCHEMA.md §4.1). Same signatures in both modes. */
export const ops = USE_MOCKS
  ? {
      runScenario: (id: string) => mockBackend.runScenario(id),
      approval: mockBackend.approval,
      plan: mockBackend.plan,
      action: mockBackend.action,
      verify: mockBackend.verify,
      close: mockBackend.close,
      putConfig: mockBackend.putConfig,
      killSwitch: (on: boolean) => mockBackend.killSwitch(on),
      reseed: async (seed: number): Promise<{ fixtures_dir: string; seed: number }> => {
        throw new ApiError(503, "SOURCE_UNAVAILABLE", `Reseed (seed ${seed}) needs the API: mock data is fixed`, {});
      },
    }
  : {
      runScenario: (id: string) => api.runScenario(id),
      approval: api.approval,
      plan: api.plan,
      action: api.action,
      verify: api.verify,
      close: api.close,
      putConfig: api.putConfig,
      killSwitch: api.killSwitch,
      reseed: api.reseed,
    };

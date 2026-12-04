// Data sources for the UI. Mocks follow SCHEMA.md §4.2 exactly, so swapping to the API is one flag.
// The mocks are generated from api/samples by web/mocks/sync_mocks.py: rerun it when the samples change.
import { api, ApiError } from "./api";
import { USE_MOCKS } from "./config";
import type { IncidentDetail, IncidentSummary } from "./types";
import incidentA from "@/mocks/incident_A.json";
import incidentB from "@/mocks/incident_B.json";
import incidentE from "@/mocks/incident_E.json";
import incidentF from "@/mocks/incident_F.json";
import incidentG from "@/mocks/incident_G.json";
import incidentH from "@/mocks/incident_H.json";
import incidentList from "@/mocks/incidents.json";
import evidenceByScenario from "@/mocks/evidence.json";

const mockIncidents: Record<string, IncidentDetail> = Object.fromEntries(
  [incidentA, incidentB, incidentE, incidentF, incidentG, incidentH].map((i) => [
    i.id,
    i as unknown as IncidentDetail,
  ]),
);
// evidence ids repeat across scenarios (the same CFG id can appear in two), so look up within the incident's scenario
const mockEvidence = evidenceByScenario as unknown as Record<string, Record<string, Record<string, unknown>>>;

function notFound(what: string, id: string): never {
  throw new ApiError(404, "NOT_FOUND", `Unknown ${what} ${id}`, { id });
}

export async function getIncidents(): Promise<IncidentSummary[]> {
  if (!USE_MOCKS) return api.incidents();
  return incidentList as IncidentSummary[];
}

export async function getIncident(id: string): Promise<IncidentDetail> {
  if (!USE_MOCKS) return api.incident(id);
  return mockIncidents[id] ?? notFound("incident", id);
}

export async function getEvidence(incidentId: string, evidenceId: string): Promise<Record<string, unknown>> {
  if (!USE_MOCKS) return api.evidence(incidentId, evidenceId);
  const inc = mockIncidents[incidentId] ?? notFound("incident", incidentId);
  return mockEvidence[inc.scenario_id]?.[evidenceId] ?? notFound("evidence", evidenceId);
}

export const getHealth = () => api.health();

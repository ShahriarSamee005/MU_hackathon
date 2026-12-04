// Data sources for the UI. Mocks follow SCHEMA.md §4.2 exactly, so swapping to the API is one flag.
import { api, ApiError } from "./api";
import { USE_MOCKS } from "./config";
import type { IncidentDetail, IncidentSummary } from "./types";
import incidentA from "@/mocks/incident_A.json";
import incidentB from "@/mocks/incident_B.json";
import incidentList from "@/mocks/incidents.json";
import evidenceMap from "@/mocks/evidence.json";

const mockIncidents: Record<string, IncidentDetail> = Object.fromEntries(
  [incidentA, incidentB].map((i) => [i.id, i as unknown as IncidentDetail]),
);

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
  const rec = (evidenceMap as Record<string, Record<string, unknown>>)[evidenceId];
  return rec ?? notFound("evidence", evidenceId);
}

export const getHealth = () => api.health();

// One flag swaps mock data for the real API (PLAN_PERSON_B B1 step 3).
// NEXT_PUBLIC_DATA_SOURCE=api  → incidents and evidence come from the API.
// anything else (default)      → web/mocks/*.json. Health always asks the API.
export const USE_MOCKS = process.env.NEXT_PUBLIC_DATA_SOURCE !== "api";

export const POLL_MS = 2000;

// Scenario runner buttons (DESIGN.md §4.1). Display list only: each button calls POST /scenarios/{id}/run.
export const SCENARIO_BUTTONS = ["A", "B", "C", "D", "E", "F", "G", "H", "Q", "R"] as const;

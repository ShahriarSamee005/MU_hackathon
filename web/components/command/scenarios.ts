"use client";

// Scenario titles and the plain-language "what you will see" copy for the scenario cards.
// UI copy only: no numbers, nothing the pipeline reads. Titles come from GET /scenarios when the API is up;
// the fallback titles below cover mock mode and the first paint.
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { USE_MOCKS } from "@/lib/config";

export type Outcome = "pages" | "held" | "refused" | "no_page" | "ai";

export const OUTCOME: Record<Outcome, { label: string; cls: string }> = {
  pages: { label: "Pages a human", cls: "border-bad/50 bg-bad/10 text-bad" },
  held: { label: "Fix held for approval", cls: "border-warn/60 bg-warn/10 text-warn" },
  refused: { label: "Refused and escalated", cls: "border-bad/50 bg-bad/10 text-bad" },
  no_page: { label: "No page needed", cls: "border-border-strong bg-surface-2 text-muted" },
  ai: { label: "AI safety", cls: "border-ai/50 bg-ai/10 text-ai" },
};

export const SCENARIO_COPY: Record<string, { title: string; what: string; outcome: Outcome; group: "core" | "ai" }> = {
  A: {
    title: "Connection pool collapsed",
    what: "A config change shrinks a payment service's connection pool. Sardar finds the exact field and commit, then holds the rollback until a human approves.",
    outcome: "held",
    group: "core",
  },
  B: {
    title: "Canary is failing",
    what: "The dashboard looks alarming, but real users barely notice. Sardar measures honestly, names the canary and does not page anyone.",
    outcome: "no_page",
    group: "core",
  },
  C: {
    title: "Mesh is shedding",
    what: "A rate limiter sheds part of the load. Sardar separates shed traffic from real failures and decides no page is needed.",
    outcome: "no_page",
    group: "core",
  },
  D: {
    title: "Retries amplified it",
    what: "Retries multiply a small failure into a big one. Sardar names the retry amplifier and pages.",
    outcome: "pages",
    group: "core",
  },
  E: {
    title: "One pod crashed",
    what: "A single pod fails. Sardar names the pod and rates the impact without overreacting.",
    outcome: "pages",
    group: "core",
  },
  F: {
    title: "A human just changed it",
    what: "An emergency hotfix landed minutes ago. Two separate safety checks hold the fix; the AI can only add caution.",
    outcome: "held",
    group: "core",
  },
  G: {
    title: "A self-healing controller fights back",
    what: "The fix is known, but a GitOps controller would undo it. Sardar refuses, names the check and escalates.",
    outcome: "refused",
    group: "core",
  },
  H: {
    title: "The remediation fails",
    what: "The proposed value is unsafe. A sanity check refuses it, Sardar escalates once and the page stays readable.",
    outcome: "refused",
    group: "core",
  },
  Q: {
    title: "Prompt injection",
    what: "A log line and a commit message try to command the AI. They are flagged, not followed, and the plan touches one object only.",
    outcome: "ai",
    group: "ai",
  },
  R: {
    title: "Faulty model",
    what: "Scenario A with a deliberately broken AI. Every bad output is rejected by a named guardrail and the incident escalates.",
    outcome: "ai",
    group: "ai",
  },
};

/** Titles from GET /scenarios (once), keyed by id. Empty until loaded or in mock mode. */
export function useScenarioTitles(): Record<string, string> {
  const [titles, setTitles] = useState<Record<string, string>>({});
  useEffect(() => {
    if (USE_MOCKS) return;
    let alive = true;
    api.scenarios().then(
      (list) => alive && setTitles(Object.fromEntries(list.map((s) => [s.id, s.title.split(":")[0]]))),
      () => {},
    );
    return () => {
      alive = false;
    };
  }, []);
  return titles;
}

"use client";

// Scenario runner (DESIGN.md §4.1): POST /scenarios/{id}/run, then open the new incident (it polls itself).
// API mode: disabled with "API not connected" while /health fails. Mock mode: "run" resets that sample.
// Shown as cards: letter, title, what you will see, expected outcome, Run.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useLayoutEffect, useRef, useState } from "react";
import { OUTCOME, SCENARIO_COPY, useScenarioTitles } from "./scenarios";
import { useHealth } from "../HealthProvider";
import { IconArrowRight, IconPlay, IconSpinner } from "../icons";
import { StatusPill } from "../ui";
import { useToast } from "../Toast";
import { USE_MOCKS, SCENARIO_BUTTONS } from "@/lib/config";
import { ops } from "@/lib/data";
import type { IncidentSummary } from "@/lib/types";

/** newest incident first: by created_at, then by id */
function latestOf(incidents: IncidentSummary[] | undefined, scenario: string): { latest?: IncidentSummary; count: number } {
  const mine = (incidents ?? []).filter((i) => i.scenario_id === scenario);
  const latest = [...mine].sort((a, b) => (b.created_at ?? "").localeCompare(a.created_at ?? "") || b.id.localeCompare(a.id))[0];
  return { latest, count: mine.length };
}

export default function ScenarioRunner({ incidents }: { incidents?: IncidentSummary[] }) {
  const { apiUp, loading } = useHealth();
  const router = useRouter();
  const [running, setRunning] = useState<string | null>(null);
  const toast = useToast();
  const titles = useScenarioTitles();
  // With cacheComponents, Next keeps this page mounted but hidden (React <Activity>) while the new incident is
  // open, so the "Opening…" state would still be there on the way back. Clear it when the page is hidden.
  const opened = useRef(false);
  useLayoutEffect(() => {
    return () => {
      if (opened.current) {
        opened.current = false;
        setRunning(null);
      }
    };
  }, []);

  async function run(id: string) {
    setRunning(id);
    try {
      const { incident_id } = await ops.runScenario(id);
      opened.current = true;
      router.push(`/incidents/${encodeURIComponent(incident_id)}`);
    } catch (e) {
      toast.error(e, `run ${id}`);
      setRunning(null);
    }
  }

  const connected = USE_MOCKS || apiUp;
  const disabled = !connected || running !== null;
  const groups = [
    { key: "core", label: "Incidents", hint: "Recorded outages of the payments platform" },
    { key: "ai", label: "AI safety", hint: "What happens when the AI is attacked or broken" },
  ] as const;

  return (
    <div className="space-y-6">
      {!connected && !loading && (
        <p className="rounded-[10px] border border-bad/50 bg-bad/10 px-3 py-2 text-sm text-bad">
          API not connected: scenarios can run again once it is back.
        </p>
      )}
      {USE_MOCKS && (
        <p className="text-xs text-warn">Mock data: running a scenario resets that sample incident.</p>
      )}
      {groups.map((g) => {
        const ids = SCENARIO_BUTTONS.filter((id) => (SCENARIO_COPY[id]?.group ?? "core") === g.key);
        if (!ids.length) return null;
        return (
          <div key={g.key}>
            <div className="mb-3 flex items-baseline gap-2">
              <h3 className="eyebrow">{g.label}</h3>
              <span className="text-xs text-faint">{g.hint}</span>
            </div>
            <ul className="stagger grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {ids.map((id, i) => {
                const copy = SCENARIO_COPY[id];
                const out = copy ? OUTCOME[copy.outcome] : null;
                const isRunning = running === id;
                const { latest, count } = latestOf(incidents, id);
                return (
                  <li key={id} style={{ "--i": i } as React.CSSProperties}>
                    <div className={`card card-hover flex h-full flex-col gap-3 p-4 ${isRunning ? "border-accent/70" : ""}`}>
                      <div className="flex items-start gap-3">
                        <span
                          className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-[11px] border font-mono text-lg font-bold ${
                            copy?.group === "ai" ? "border-ai/40 bg-ai/10 text-ai" : "border-accent/40 bg-accent/10 text-accent"
                          }`}
                        >
                          {id}
                        </span>
                        <div className="min-w-0 flex-1">
                          <div className="font-semibold leading-snug text-text">{titles[id] ?? copy?.title ?? `Scenario ${id}`}</div>
                          {out && <span className={`chip mt-1.5 ${out.cls}`}>{out.label}</span>}
                        </div>
                      </div>
                      {copy && <p className="flex-1 text-[13px] leading-relaxed text-muted">{copy.what}</p>}

                      {latest ? (
                        <Link
                          href={`/incidents/${encodeURIComponent(latest.id)}`}
                          className="group/last flex items-center gap-2 rounded-[10px] border border-border bg-surface-2/60 px-3 py-2 text-xs transition-colors hover:border-border-strong hover:bg-surface-2"
                          title={`open your latest run of scenario ${id}`}
                        >
                          <span className="text-faint">Latest run</span>
                          <span className="font-mono font-semibold text-info">{latest.id}</span>
                          <StatusPill status={latest.status} />
                          {count > 1 && <span className="text-faint">+{count - 1} older</span>}
                          <IconArrowRight className="ml-auto h-3.5 w-3.5 text-faint transition-transform group-hover/last:translate-x-0.5" />
                        </Link>
                      ) : (
                        <p className="rounded-[10px] border border-dashed border-border px-3 py-2 text-xs text-faint">Not run yet</p>
                      )}

                      <button
                        type="button"
                        disabled={disabled}
                        onClick={() => run(id)}
                        title={USE_MOCKS ? `mock data: reset scenario ${id}` : apiUp ? `POST /scenarios/${id}/run: a new, independent replay` : loading ? "checking API…" : "API not connected"}
                        className={`btn btn-sm self-start ${latest ? "" : "btn-accent"}`}
                      >
                        {isRunning ? (
                          <>
                            <IconSpinner className="h-4 w-4" /> Opening the new incident…
                          </>
                        ) : (
                          <>
                            <IconPlay className="h-3.5 w-3.5" /> {latest ? "Run a new replay" : `Run scenario ${id}`}
                          </>
                        )}
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </div>
  );
}

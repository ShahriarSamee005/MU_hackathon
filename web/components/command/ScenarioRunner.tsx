"use client";

// Scenario runner (DESIGN.md §4.1): POST /scenarios/{id}/run, then open the new incident (it polls itself).
// API mode: disabled with "API not connected" while /health fails. Mock mode: "run" resets that sample.
import { useRouter } from "next/navigation";
import { useState } from "react";
import ReseedControl from "./ReseedControl";
import { useHealth } from "../HealthProvider";
import { useToast } from "../Toast";
import { USE_MOCKS, SCENARIO_BUTTONS } from "@/lib/config";
import { ops } from "@/lib/data";

export default function ScenarioRunner() {
  const { apiUp, loading } = useHealth();
  const router = useRouter();
  const [running, setRunning] = useState<string | null>(null);
  const toast = useToast();

  async function run(id: string) {
    setRunning(id);
    try {
      const { incident_id } = await ops.runScenario(id);
      router.push(`/incidents/${encodeURIComponent(incident_id)}`);
    } catch (e) {
      toast.error(e, `run ${id}`);
    } finally {
      setRunning(null);
    }
  }

  const connected = USE_MOCKS || apiUp;
  const disabled = !connected || running !== null;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-muted">Run scenario</span>
        {SCENARIO_BUTTONS.map((id) => (
          <button
            key={id}
            type="button"
            disabled={disabled}
            onClick={() => run(id)}
            title={USE_MOCKS ? `mock data: reset scenario ${id}` : apiUp ? `POST /scenarios/${id}/run` : loading ? "checking API…" : "API not connected"}
            className="h-8 min-w-8 rounded-[8px] border border-border bg-surface-2 px-2 font-mono font-semibold text-text hover:border-accent hover:text-accent disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:border-border disabled:hover:text-text"
          >
            {running === id ? "…" : id}
          </button>
        ))}
        {USE_MOCKS ? (
          <span className="text-xs text-muted">mock data</span>
        ) : (
          !apiUp && !loading && <span className="text-xs text-bad">API not connected</span>
        )}
        <div className="ml-auto">
          <ReseedControl />
        </div>
      </div>
    </div>
  );
}

"use client";

// Scenario runner (DESIGN.md §4.1): disabled with "API not connected" while /health fails.
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useHealth } from "../HealthProvider";
import { api, ApiError } from "@/lib/api";
import { SCENARIO_BUTTONS } from "@/lib/config";

export default function ScenarioRunner() {
  const { apiUp, loading } = useHealth();
  const router = useRouter();
  const [running, setRunning] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run(id: string) {
    setRunning(id);
    setError(null);
    try {
      const { incident_id } = await api.runScenario(id);
      router.push(`/incidents/${encodeURIComponent(incident_id)}`);
    } catch (e) {
      setError(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setRunning(null);
    }
  }

  const disabled = !apiUp || running !== null;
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
            title={apiUp ? `POST /scenarios/${id}/run` : loading ? "checking API…" : "API not connected"}
            className="h-8 min-w-8 rounded-[8px] border border-border bg-surface-2 px-2 font-mono font-semibold text-text hover:border-accent hover:text-accent disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:border-border disabled:hover:text-text"
          >
            {running === id ? "…" : id}
          </button>
        ))}
        {!apiUp && !loading && <span className="text-xs text-bad">API not connected</span>}
      </div>
      {error && (
        <p role="alert" className="font-mono text-xs text-bad">
          {error}
        </p>
      )}
    </div>
  );
}

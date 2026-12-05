"use client";

// PlatformStrip (DESIGN.md §3): API ● DB ● AI ● Mode, from GET /health.
import { useHealth } from "./HealthProvider";
import { USE_MOCKS } from "@/lib/config";

type Dot = "ok" | "bad" | "unknown";

function Light({ label, state, title }: { label: string; state: Dot; title: string }) {
  const color = state === "ok" ? "bg-ok" : state === "bad" ? "bg-bad" : "bg-faint";
  const word = state === "ok" ? "up" : state === "bad" ? "down" : "unknown";
  return (
    <span className="flex items-center gap-1.5" title={title} aria-label={`${label} ${word}`}>
      <span className="relative flex h-2 w-2">
        {state === "bad" && <span className="absolute inset-0 rounded-full bg-bad animate-pulse-ring" />}
        <span className={`relative h-2 w-2 rounded-full ${color}`} />
      </span>
      <span className={state === "bad" ? "text-bad" : "text-text"}>{label}</span>
    </span>
  );
}

export default function PlatformStrip() {
  const { data, loading, apiUp } = useHealth();
  const api: Dot = loading ? "unknown" : apiUp ? "ok" : "bad";
  // A field missing from /health means "not reported yet" (grey), not "down" (red).
  const db: Dot = !apiUp || !data?.db ? "unknown" : data.db === "ok" ? "ok" : "bad";
  const ai: Dot = !apiUp || !data?.ai ? "unknown" : data.ai.available ? "ok" : "bad";
  const degraded = data?.mode === "degraded";

  return (
    <div
      className="flex items-center gap-3 rounded-full border border-border bg-surface/80 px-3 py-1.5 text-xs"
      aria-label="Platform health"
      title="Live health of the Sardar API, its database and the AI model"
    >
      <span className="hidden font-medium text-faint lg:inline">System</span>
      <Light label="API" state={api} title={apiUp ? "API ok" : loading ? "checking" : "API unavailable"} />
      <Light label="DB" state={db} title={`database: ${data?.db ?? "unknown"}`} />
      <Light
        label="AI"
        state={ai}
        title={data?.ai ? `${data.ai.adapter} · ${data.ai.available ? "available" : "unavailable"}` : "unknown"}
      />
      {data?.ai && apiUp && <span className="font-mono text-ai" title="AI brain in use">{data.ai.adapter}</span>}
      <span className="h-3.5 w-px bg-border" aria-hidden />
      <span className="text-muted">
        Mode{" "}
        <span
          className={`font-medium ${degraded ? "text-warn" : "text-text"}`}
          title={
            degraded
              ? data?.db === "down"
                ? "database unreachable: read-only, execution refused"
                : "AI unavailable: rules reading and manual review; execution still allowed"
              : undefined
          }
        >
          {apiUp && data?.mode ? data.mode : "—"}
        </span>
      </span>
      {USE_MOCKS && (
        <span className="chip border-warn/60 text-warn" title="NEXT_PUBLIC_DATA_SOURCE is not 'api'">
          mock data
        </span>
      )}
    </div>
  );
}

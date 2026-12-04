"use client";

// PlatformStrip (DESIGN.md §3): API ● DB ● AI ● Mode, from GET /health.
import { useHealth } from "./HealthProvider";
import { USE_MOCKS } from "@/lib/config";

type Dot = "ok" | "bad" | "unknown";

function Light({ label, state, title }: { label: string; state: Dot; title: string }) {
  const color = state === "ok" ? "bg-ok" : state === "bad" ? "bg-bad" : "bg-muted/50";
  return (
    <span className="flex items-center gap-1" title={title}>
      {label}
      <span className={`inline-block h-2 w-2 rounded-full ${color}`} />
    </span>
  );
}

export default function PlatformStrip() {
  const { data, loading, apiUp } = useHealth();
  const api: Dot = loading ? "unknown" : apiUp ? "ok" : "bad";
  // A field missing from /health means "not reported yet" (grey), not "down" (red).
  const db: Dot = !apiUp || !data?.db ? "unknown" : data.db === "ok" ? "ok" : "bad";
  const ai: Dot = !apiUp || !data?.ai ? "unknown" : data.ai.available ? "ok" : "bad";

  return (
    <div className="flex items-center gap-3 font-mono text-xs text-muted" aria-label="Platform health">
      <Light label="API" state={api} title={apiUp ? "API ok" : loading ? "checking" : "API unavailable"} />
      <Light label="DB" state={db} title={data?.db ?? "unknown"} />
      <Light
        label="AI"
        state={ai}
        title={data?.ai ? `${data.ai.adapter} · ${data.ai.available ? "available" : "unavailable"}` : "unknown"}
      />
      {data?.ai && apiUp && <span className="text-ai">({data.ai.adapter})</span>}
      <span>
        Mode:{" "}
        <span
          className={data?.mode === "degraded" ? "text-warn" : "text-text"}
          title={
            data?.mode === "degraded"
              ? data.db === "down"
                ? "database unreachable: read-only, execution refused"
                : "AI unavailable: rules reading and manual review; execution still allowed"
              : undefined
          }
        >
          {apiUp && data?.mode ? data.mode : "—"}
        </span>
      </span>
      {USE_MOCKS && (
        <span className="rounded border border-warn/60 px-1 text-warn" title="NEXT_PUBLIC_DATA_SOURCE is not 'api'">
          mock data
        </span>
      )}
    </div>
  );
}

"use client";

// Incident list (DESIGN.md §4.1): SeverityBadge, StatusPill, service, burn, age.
import Link from "next/link";
import { useSyncExternalStore } from "react";
import { SeverityBadge, SkeletonRows, StatusPill } from "../ui";
import { age, burn } from "@/lib/format";
import type { IncidentSummary } from "@/lib/types";

// "now" for ages, refreshed every 30 s; server render shows no age (avoids hydration mismatch).
let nowValue = 0;
const subscribeNow = (cb: () => void) => {
  const t = setInterval(() => {
    nowValue = Date.now();
    cb();
  }, 30_000);
  return () => clearInterval(t);
};
const getNow = () => (nowValue ||= Date.now());

export default function IncidentList({
  incidents,
  loading,
}: {
  incidents: IncidentSummary[] | undefined;
  loading: boolean;
}) {
  const now = useSyncExternalStore(subscribeNow, getNow, () => 0);

  if (loading && !incidents) return <SkeletonRows rows={4} />;
  if (!incidents || incidents.length === 0) {
    return <p className="py-6 text-center text-muted">No incidents yet. Run a scenario above.</p>;
  }

  return (
    <table className="w-full border-collapse text-sm">
      <thead>
        <tr className="text-left text-xs text-muted">
          <th className="py-1 pr-3 font-normal">Severity</th>
          <th className="py-1 pr-3 font-normal">Incident</th>
          <th className="py-1 pr-3 font-normal">Scenario</th>
          <th className="py-1 pr-3 font-normal">Status</th>
          <th className="py-1 pr-3 font-normal">Service / edge</th>
          <th className="py-1 pr-3 text-right font-normal">Burn</th>
          <th className="py-1 text-right font-normal">Age</th>
        </tr>
      </thead>
      <tbody>
        {incidents.map((i) => (
          <tr key={i.id} className="border-t border-border hover:bg-surface-2">
            <td className="py-2 pr-3">
              <SeverityBadge severity={i.severity} />
            </td>
            <td className="py-2 pr-3 font-mono">
              <Link href={`/incidents/${encodeURIComponent(i.id)}`} className="text-info hover:underline">
                {i.id}
              </Link>
            </td>
            <td className="py-2 pr-3 font-mono">{i.scenario_id}</td>
            <td className="py-2 pr-3">
              <StatusPill status={i.status} />
            </td>
            <td className="py-2 pr-3 font-mono text-xs">{i.failing_edge ?? i.service ?? "—"}</td>
            <td className={`num py-2 pr-3 ${(i.burn ?? 0) >= 1 ? "text-bad" : "text-text"}`}>
              {i.burn != null ? burn(i.burn) : "—"}
            </td>
            <td className="num py-2 text-muted">{i.created_at && now ? age(i.created_at, now) : ""}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

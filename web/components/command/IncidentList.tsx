"use client";

// Incident list (DESIGN.md §4.1): SeverityBadge, StatusPill, service, burn, age. Each row opens the incident.
import Link from "next/link";
import { useSyncExternalStore } from "react";
import { SCENARIO_COPY, useScenarioTitles } from "./scenarios";
import { IconChevronRight, IconFlag } from "../icons";
import { Empty, SeverityBadge, SkeletonRows, StatusPill } from "../ui";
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

const COLS = "grid-cols-[minmax(0,1.6fr)_minmax(0,1.3fr)_5.5rem_minmax(0,1.2fr)_4.5rem_5.5rem_1rem]";

export default function IncidentList({
  incidents,
  loading,
}: {
  incidents: IncidentSummary[] | undefined;
  loading: boolean;
}) {
  const now = useSyncExternalStore(subscribeNow, getNow, () => 0);
  const titles = useScenarioTitles();

  if (loading && !incidents) return <SkeletonRows rows={4} />;
  if (!incidents || incidents.length === 0) {
    return (
      <Empty icon={<IconFlag className="h-5 w-5" />} title="No incidents yet">
        Run a scenario above. Sardar opens an incident and walks it through observe, attribute, decide and act.
      </Empty>
    );
  }

  return (
    <div className="-mx-2 overflow-x-auto">
      <div className="min-w-[760px] px-2" role="table" aria-label="Incidents">
        <div role="row" className={`grid ${COLS} gap-3 border-b border-border px-3 pb-2 text-[11px] font-medium uppercase tracking-wider text-faint`}>
          <span role="columnheader">Incident</span>
          <span role="columnheader">Status</span>
          <span role="columnheader">Severity</span>
          <span role="columnheader">Service / edge</span>
          <span role="columnheader" className="text-right" title="how fast the error budget burns (1× = exactly on budget)">
            Burn
          </span>
          <span role="columnheader" className="text-right">
            Opened
          </span>
          <span />
        </div>
        <ul className="stagger">
          {incidents.map((i, n) => (
            <li key={i.id} role="row" style={{ "--i": Math.min(n, 10) } as React.CSSProperties}>
              <Link
                href={`/incidents/${encodeURIComponent(i.id)}`}
                className={`group grid ${COLS} items-center gap-3 rounded-[10px] border-b border-border/60 px-3 py-3 transition-colors duration-150 hover:bg-surface-2`}
              >
                <span role="cell" className="min-w-0">
                  <span className="block font-mono text-sm font-semibold text-info group-hover:underline">{i.id}</span>
                  <span className="block truncate text-xs text-muted">
                    <span className="font-mono">{i.scenario_id}</span> · {titles[i.scenario_id] ?? SCENARIO_COPY[i.scenario_id]?.title ?? "scenario"}
                  </span>
                </span>
                <span role="cell">
                  <StatusPill status={i.status} />
                </span>
                <span role="cell">
                  <SeverityBadge severity={i.severity} />
                </span>
                <span role="cell" className="truncate font-mono text-xs text-text">
                  {i.failing_edge ?? i.service ?? "—"}
                </span>
                <span role="cell" className={`num text-sm font-semibold ${(i.burn ?? 0) >= 1 ? "text-bad" : "text-text"}`}>
                  {i.burn != null ? burn(i.burn) : "—"}
                </span>
                <span role="cell" className="num text-xs text-muted">
                  {i.created_at && now ? age(i.created_at, now) : ""}
                </span>
                <IconChevronRight className="h-4 w-4 text-faint transition-transform duration-200 group-hover:translate-x-0.5 group-hover:text-text" />
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

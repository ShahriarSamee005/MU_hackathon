// Error budget strip (DESIGN.md §4.1): remaining per service + which incidents consumed it.
import Link from "next/link";
import { IconGauge } from "../icons";
import { Empty } from "../ui";
import { budgetPct, pctNum } from "@/lib/format";
import type { IncidentSummary } from "@/lib/types";

export default function BudgetStrip({ incidents }: { incidents: IncidentSummary[] | undefined }) {
  const consumers = (incidents ?? []).filter((i) => (i.budget_consumed_pct ?? 0) > 0);
  const byService = new Map<string, IncidentSummary[]>();
  for (const i of consumers) {
    const s = i.service ?? "unknown";
    byService.set(s, [...(byService.get(s) ?? []), i]);
  }
  if (byService.size === 0) {
    return (
      <Empty icon={<IconGauge className="h-5 w-5" />} title="No budget consumed by recorded incidents">
        When an incident lets real users fail, the share of the error budget it used shows here per service.
      </Empty>
    );
  }
  return (
    <ul className="stagger grid gap-3 md:grid-cols-2">
      {[...byService].map(([service, list], n) => {
        const used = list.reduce((t, i) => t + (i.budget_consumed_pct ?? 0), 0);
        const remaining = Math.max(0, 100 - used);
        const tone = remaining < 50 ? "text-bad" : remaining < 80 ? "text-warn" : "text-ok";
        const bar = remaining < 50 ? "bg-bad" : remaining < 80 ? "bg-warn" : "bg-ok";
        return (
          <li key={service} className="rounded-[12px] border border-border bg-surface-2/60 p-4" style={{ "--i": n } as React.CSSProperties}>
            <div className="flex items-baseline justify-between gap-3">
              <span className="font-mono text-sm font-semibold">{service}</span>
              <span className="text-xs text-muted">
                remaining <span className={`font-mono text-base font-semibold tabular-nums ${tone}`}>{pctNum(remaining)}</span>
              </span>
            </div>
            <div className="mt-2 h-2 overflow-hidden rounded-full bg-bg" aria-hidden>
              <div
                className={`h-full origin-left rounded-full ${bar} transition-transform duration-700`}
                style={{ transform: `scaleX(${remaining / 100})` }}
              />
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs text-muted">
              consumed by
              {list.map((i) => (
                <Link
                  key={i.id}
                  href={`/incidents/${encodeURIComponent(i.id)}`}
                  className="chip border-border-strong font-mono text-text transition-colors hover:border-info hover:text-info"
                >
                  {i.id} {budgetPct(i.budget_consumed_pct ?? 0)}
                </Link>
              ))}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

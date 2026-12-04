// Error budget strip (DESIGN.md §4.1): remaining per service + which incidents consumed it.
import { pctNum } from "@/lib/format";
import type { IncidentSummary } from "@/lib/types";

export default function BudgetStrip({ incidents }: { incidents: IncidentSummary[] | undefined }) {
  const consumers = (incidents ?? []).filter((i) => (i.budget_consumed_pct ?? 0) > 0);
  const byService = new Map<string, IncidentSummary[]>();
  for (const i of consumers) {
    const s = i.service ?? "unknown";
    byService.set(s, [...(byService.get(s) ?? []), i]);
  }
  if (byService.size === 0) {
    return <p className="text-muted">No budget consumed by recorded incidents.</p>;
  }
  return (
    <ul className="space-y-1">
      {[...byService].map(([service, list]) => {
        const used = list.reduce((t, i) => t + (i.budget_consumed_pct ?? 0), 0);
        const remaining = Math.max(0, 100 - used);
        return (
          <li key={service} className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <span className="font-mono">{service}</span>
            <span>
              remaining{" "}
              <span className={`font-mono tabular-nums ${remaining < 50 ? "text-bad" : "text-ok"}`}>
                {pctNum(remaining)}
              </span>
            </span>
            <div className="h-1.5 w-40 overflow-hidden rounded bg-surface-2" aria-hidden>
              <div className="h-full bg-ok" style={{ width: `${remaining}%` }} />
            </div>
            <span className="text-muted">
              consumed by:{" "}
              {list.map((i) => (
                <span key={i.id} className="mr-2 font-mono text-text">
                  {i.id} {pctNum(i.budget_consumed_pct ?? 0, (i.budget_consumed_pct ?? 0) < 0.1 ? 4 : 2)}
                </span>
              ))}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

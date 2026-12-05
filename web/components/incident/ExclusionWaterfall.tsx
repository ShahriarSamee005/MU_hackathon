// ExclusionWaterfall (DESIGN.md §3): Raw → −each rule → User-visible.
// Each rule shows the count it removed and the SLI without that rule. Shows the math (DESIGN §1.1).
import { int, pct } from "@/lib/format";
import type { ObserveResult } from "@/lib/types";

// Short display names for rule ids that do not fit the column; the full id stays in the tooltip.
const RULE_LABEL: Record<string, string> = { "mesh-local-rate-limit": "rate-limit" };

function Bar({ total, errors, scale, tone = "bg-info/40" }: { total: number; errors: number; scale: number; tone?: string }) {
  const w = scale > 0 ? (total / scale) * 100 : 0;
  const e = total > 0 ? (errors / total) * 100 : 0;
  return (
    <div className="h-3 w-full rounded-full bg-surface-2" aria-hidden>
      <div className={`relative h-full overflow-hidden rounded-full ${tone} transition-[width] duration-700 ease-out`} style={{ width: `${w}%` }}>
        <div className="absolute inset-y-0 right-0 bg-bad" style={{ width: `${e}%` }} />
      </div>
    </div>
  );
}

export default function ExclusionWaterfall({ observe }: { observe: ObserveResult }) {
  const o = observe;
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-[minmax(6rem,11rem)_minmax(4rem,1fr)_auto] items-center gap-x-3 gap-y-2.5">
      <div className="contents">
        <span className="text-muted">Raw</span>
        <Bar total={o.raw_total} errors={o.raw_errors} scale={o.raw_total} />
        <span className="num whitespace-nowrap">
          {int(o.raw_errors)} / {int(o.raw_total)} = {pct(o.raw_error_rate)}
        </span>
      </div>

      {o.exclusions.map((x) => (
        <div key={x.rule_id} className="contents">
          <span
            title={`${x.rule_id}: ${x.explain}`}
            className={`truncate font-mono text-xs ${x.enabled ? "text-text" : "text-muted line-through"}`}
          >
            −{RULE_LABEL[x.rule_id] ?? x.rule_id}
          </span>
          <div className="h-3 w-full rounded-full bg-surface-2" aria-hidden>
            <div
              className={`h-full rounded-full ${x.removed > 0 ? "bg-warn/60" : ""} transition-[width] duration-700 ease-out`}
              style={{ width: `${o.raw_total ? (x.removed / o.raw_total) * 100 : 0}%` }}
            />
          </div>
          <span className="num whitespace-nowrap text-xs">
            <span className={x.removed > 0 ? "text-warn" : "text-muted"}>removed {int(x.removed)}</span>
            <span className="text-muted"> · SLI without rule </span>
            {pct(x.sli_without_rule, 2)}
            {!x.enabled && <span className="text-muted"> · off</span>}
          </span>
        </div>
      ))}

      <div className="col-span-3 border-t border-border" aria-hidden />
      <div className="contents">
        <span className="font-semibold">User-visible</span>
        <Bar total={o.user_visible_total} errors={o.user_visible_errors} scale={o.raw_total} tone="bg-accent/40" />
        <span className={`num whitespace-nowrap font-semibold ${o.is_burning ? "text-bad" : "text-ok"}`}>
          {int(o.user_visible_errors)} / {int(o.user_visible_total)} = {pct(o.user_visible_error_rate)}
        </span>
      </div>
      </div>
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
        <span>
          SLI <span className="font-mono text-text">{pct(o.sli, 2)}</span> vs objective{" "}
          <span className="font-mono text-text">{pct(o.objective, 1)}</span>
        </span>
        <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-bad" /> errors</span>
        <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-warn/60" /> removed by an exclusion</span>
        <span className="text-faint">hover a rule for why it is excluded</span>
      </p>
      {o.path_mismatch_warning && <p className="text-xs text-warn">⚠ {o.path_mismatch_warning}</p>}
    </div>
  );
}

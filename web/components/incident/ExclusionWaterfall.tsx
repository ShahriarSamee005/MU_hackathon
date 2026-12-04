// ExclusionWaterfall (DESIGN.md §3): Raw → −each rule → User-visible.
// Each rule shows the count it removed and the SLI without that rule. Shows the math (DESIGN §1.1).
import { int, pct } from "@/lib/format";
import type { ObserveResult } from "@/lib/types";

function Bar({ total, errors, scale, tone = "bg-info/40" }: { total: number; errors: number; scale: number; tone?: string }) {
  const w = scale > 0 ? (total / scale) * 100 : 0;
  const e = total > 0 ? (errors / total) * 100 : 0;
  return (
    <div className="h-3 w-full rounded bg-surface-2" aria-hidden>
      <div className={`relative h-full rounded ${tone}`} style={{ width: `${w}%` }}>
        <div className="absolute inset-y-0 right-0 rounded-r bg-bad" style={{ width: `${e}%` }} />
      </div>
    </div>
  );
}

export default function ExclusionWaterfall({ observe }: { observe: ObserveResult }) {
  const o = observe;
  return (
    <div className="space-y-2">
      <div className="grid grid-cols-[11rem_1fr_15rem] items-center gap-3">
        <span className="text-muted">Raw</span>
        <Bar total={o.raw_total} errors={o.raw_errors} scale={o.raw_total} />
        <span className="num">
          {int(o.raw_errors)} / {int(o.raw_total)} = {pct(o.raw_error_rate)}
        </span>
      </div>

      {o.exclusions.map((x) => (
        <div key={x.rule_id} className="grid grid-cols-[11rem_1fr_15rem] items-center gap-3" title={x.explain}>
          <span className={`truncate font-mono text-xs ${x.enabled ? "text-text" : "text-muted line-through"}`}>
            −{x.rule_id}
          </span>
          <div className="h-3 w-full rounded bg-surface-2" aria-hidden>
            <div
              className={`h-full rounded ${x.removed > 0 ? "bg-warn/60" : ""}`}
              style={{ width: `${o.raw_total ? (x.removed / o.raw_total) * 100 : 0}%` }}
            />
          </div>
          <span className="num text-xs">
            <span className={x.removed > 0 ? "text-warn" : "text-muted"}>removed {int(x.removed)}</span>
            <span className="text-muted"> · SLI without rule </span>
            {pct(x.sli_without_rule, 2)}
            {!x.enabled && <span className="text-muted"> · off</span>}
          </span>
        </div>
      ))}

      <div className="grid grid-cols-[11rem_1fr_15rem] items-center gap-3 border-t border-border pt-2">
        <span className="font-semibold">User-visible</span>
        <Bar total={o.user_visible_total} errors={o.user_visible_errors} scale={o.raw_total} tone="bg-accent/40" />
        <span className={`num font-semibold ${o.is_burning ? "text-bad" : "text-ok"}`}>
          {int(o.user_visible_errors)} / {int(o.user_visible_total)} = {pct(o.user_visible_error_rate)}
        </span>
      </div>
      <p className="text-xs text-muted">
        SLI {pct(o.sli, 2)} vs objective {pct(o.objective, 1)} · red = errors · amber = removed by an exclusion
        {" · "}hover a rule for why it is excluded
      </p>
      {o.path_mismatch_warning && <p className="text-xs text-warn">⚠ {o.path_mismatch_warning}</p>}
    </div>
  );
}

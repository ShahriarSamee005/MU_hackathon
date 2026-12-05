// BurnGauge (DESIGN.md §3): short and long bars against the tier lines (from the burn result),
// single-window value beside, and an assumption chip with the other assumption's value muted.
// Log scale, because burn ranges from 0.1× to ~700×.
import { burn as fmt } from "@/lib/format";
import type { BurnResult } from "@/lib/types";

const MIN = 0.1;
const MAX = 1000;
const pos = (x: number) => {
  const v = Math.min(Math.max(x, MIN), MAX);
  return ((Math.log10(v) - Math.log10(MIN)) / (Math.log10(MAX) - Math.log10(MIN))) * 100;
};

function Row({ label, value, factors }: { label: string; value: number; factors: number[] }) {
  const firing = factors.some((f) => value >= f);
  return (
    <div className="grid grid-cols-[7rem_1fr_4.5rem] items-center gap-3">
      <span className="font-mono text-xs text-muted">{label}</span>
      <div className="relative h-4 rounded-full bg-surface-2">
        <div
          className={`h-full origin-left rounded-full ${firing ? "bg-gradient-to-r from-bad/70 to-bad" : "bg-gradient-to-r from-ok/60 to-ok"} transition-transform duration-700 ease-out`}
          style={{ width: "100%", transform: `scaleX(${pos(value) / 100})` }}
        />
        {factors.map((f) => (
          <div key={f} className="absolute inset-y-[-3px] w-px bg-text/70" style={{ left: `${pos(f)}%` }} title={`tier line ${f}×`} />
        ))}
      </div>
      <span className={`num font-semibold ${firing ? "text-bad" : "text-ok"}`}>{fmt(value)}</span>
    </div>
  );
}

export default function BurnGauge({ burn }: { burn: BurnResult }) {
  const factors = [...new Set(burn.tiers.map((t) => t.factor))];
  const sustained = burn.assumption === "sustained";
  const other = sustained ? burn.long_burn_clean_prior : burn.long_burn_sustained;
  const otherLabel = sustained ? "clean prior" : "sustained";

  return (
    <div className="space-y-2">
      <Row label={`short (${burn.short_window})`} value={burn.short_burn} factors={factors} />
      <Row label={`long (${burn.long_window})`} value={burn.long_burn_used} factors={factors} />
      <div className="grid grid-cols-[7rem_1fr_4.5rem] gap-3">
        <span />
        <div className="relative h-4 font-mono text-[10px] text-muted">
          {factors.map((f) => (
            <span key={f} className="absolute -translate-x-1/2" style={{ left: `${pos(f)}%` }}>
              {f}×
            </span>
          ))}
        </div>
        <span />
      </div>
      <p className="text-[11px] text-faint">Log scale. White ticks are the tier thresholds; a bar past a tick fires that tier.</p>
      <div className="flex flex-wrap items-center gap-3 text-xs">
        <span className="chip border-info/60 text-info" title="long-window assumption (change it in Settings)">
          assumption: {burn.assumption.replace("_", " ")}
        </span>
        <span className="text-muted">
          {fmt(other)} if {otherLabel}
        </span>
        <span className="text-muted">
          single-window <span className="font-mono text-text">{fmt(burn.single_window_burn)}</span>
        </span>
      </div>
    </div>
  );
}

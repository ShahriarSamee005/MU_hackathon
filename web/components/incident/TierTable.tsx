// TierTable (DESIGN.md §3): tier, long, short, factor, fires ✔/✖.
// Covered tiers only (team decision, P2): a tier is judged only when the data spans its SHORT window.
// A tier whose short window is longer than the data (BurnResult.short_window) shows "not enough data", not ✖:
// it did not pass, it was never evaluated. This mirrors api/app/domain/burn.py is_covered().
import type { TierResult } from "@/lib/types";

const UNIT_SECONDS: Record<string, number> = { s: 1, m: 60, h: 3600, d: 86400 };

/** "5m" -> 300, "2h" -> 7200. Unknown format -> null (the tier is then shown as evaluated). */
function windowSeconds(w: string): number | null {
  const m = /^(\d+(?:\.\d+)?)\s*([smhd])$/.exec(w.trim());
  return m ? Number(m[1]) * UNIT_SECONDS[m[2]] : null;
}

export function isCovered(tier: TierResult, dataWindow: string): boolean {
  const short = windowSeconds(tier.short);
  const data = windowSeconds(dataWindow);
  return short === null || data === null || short <= data;
}

export default function TierTable({ tiers, dataWindow }: { tiers: TierResult[]; dataWindow: string }) {
  const uncovered = tiers.filter((t) => !isCovered(t, dataWindow)).length;
  return (
    <div>
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-muted">
            <th className="py-1 font-normal">Tier</th>
            <th className="py-1 font-normal">Long</th>
            <th className="py-1 font-normal">Short</th>
            <th className="py-1 text-right font-normal">Factor</th>
            <th className="py-1 text-right font-normal">Fires</th>
          </tr>
        </thead>
        <tbody className="font-mono">
          {tiers.map((t) => {
            const covered = isCovered(t, dataWindow);
            return (
              <tr key={t.tier} className={`border-t border-border transition-colors hover:bg-surface-2/50 ${covered ? "" : "text-faint"}`}>
                <td className="py-1">{t.tier}</td>
                <td className="py-1">{t.long}</td>
                <td className="py-1">{t.short}</td>
                <td className="num py-1">{t.factor}×</td>
                {covered ? (
                  <td className={`py-1 text-right font-semibold ${t.fires ? "text-bad" : "text-muted"}`}>
                    {t.fires ? "✔ fires" : "✖ quiet"}
                  </td>
                ) : (
                  <td className="py-1 text-right font-sans text-xs" title={`needs ${t.short} of data; we have ${dataWindow}`}>
                    not enough data
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
      {uncovered > 0 && (
        <p className="mt-1 text-xs text-muted">
          Only tiers whose short window fits in the {dataWindow} of data are judged; {uncovered} of {tiers.length} are
          not evaluated.
        </p>
      )}
    </div>
  );
}

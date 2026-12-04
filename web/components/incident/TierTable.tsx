// TierTable (DESIGN.md §3): tier, long, short, factor, fires ✔/✖.
import type { TierResult } from "@/lib/types";

export default function TierTable({ tiers }: { tiers: TierResult[] }) {
  return (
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
        {tiers.map((t) => (
          <tr key={t.tier} className="border-t border-border">
            <td className="py-1">{t.tier}</td>
            <td className="py-1">{t.long}</td>
            <td className="py-1">{t.short}</td>
            <td className="num py-1">{t.factor}×</td>
            <td className={`py-1 text-right font-semibold ${t.fires ? "text-bad" : "text-muted"}`}>
              {t.fires ? "✔" : "✖"}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

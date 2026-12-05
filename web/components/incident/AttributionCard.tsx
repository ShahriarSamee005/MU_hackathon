// AttributionCard + RuledOutList (DESIGN.md §3).
// Wording follows the attribution: "caused by" vs "correlated with". Abstain shows what is missing.
import { EvidenceChip } from "./Evidence";
import { duration, shortAuthor } from "@/lib/format";
import type { Attribution, Candidate } from "@/lib/types";

const MECHANISM: Record<string, string> = {
  UO: "upstream overflow (UO)",
  UH: "no healthy upstream (UH)",
  UT: "upstream timeout (UT)",
  URX: "retry limit exceeded (URX)",
  RL: "rate limited (RL)",
  UC: "upstream connection termination (UC)",
  UPSTREAM_5XX: "upstream 5xx",
  CANARY: "canary subset failing",
};

function candidateLabel(c: Candidate) {
  const f = c.fields[0];
  return `${c.commit_sha ?? "no commit"} · ${c.object_kind}/${c.object_name}${f ? ` · ${f.field.split(".").pop()} ${f.previous_value} → ${f.current_value}` : ""}`;
}

export function RuledOutList({ items }: { items: Candidate[] }) {
  if (items.length === 0) return <p className="text-xs text-muted">No other candidates in the change window.</p>;
  return (
    <ul className="space-y-1">
      {items.map((c, i) => (
        <li key={`${c.commit_sha}-${i}`} className="text-sm">
          <span className="font-mono text-xs text-muted line-through">{candidateLabel(c)}</span>
          {c.ruled_out_reason && <span className="ml-2 text-muted">— {c.ruled_out_reason}</span>}
        </li>
      ))}
    </ul>
  );
}

export default function AttributionCard({ attribution: a }: { attribution: Attribution }) {
  const attributed = a.outcome === "attributed" && a.object_kind;
  const human = a.author_type === "human" || a.author_type === "unknown";

  return (
    <div className="space-y-4">
      {attributed ? (
        <div className="space-y-2 rounded-[12px] border border-border bg-surface-2/50 p-4">
          <div className={`text-xs font-semibold uppercase tracking-wider ${a.wording === "caused_by" ? "text-bad" : "text-warn"}`}>
            {a.wording === "caused_by" ? "Caused by" : "Correlated with"}
          </div>
          <div className="font-mono text-lg font-semibold text-text">
            {a.object_kind}/{a.object_name}
          </div>
          <ul className="space-y-1 font-mono text-sm">
            {a.fields.map((f) => (
              <li key={f.field} className="flex flex-wrap items-baseline gap-x-2">
                <span className="text-muted">{f.field}</span>
                <span className="rounded bg-ok/10 px-1.5 text-ok">{f.previous_value}</span>
                <span className="text-faint">→</span>
                <span className="rounded bg-bad/10 px-1.5 font-semibold text-bad">{f.current_value}</span>
              </li>
            ))}
          </ul>
          <p className="text-xs text-faint">was → is now (the value restored by the fix is on the left)</p>
          <div className="border-t border-border pt-2 text-sm text-muted">
            commit <span className="font-mono text-text">{a.change_event ?? "—"}</span> ·{" "}
            <span className="font-mono text-text">{shortAuthor(a.author)}</span>{" "}
            <span className={human ? "text-warn" : "text-muted"}>({a.author_type ?? "unknown"})</span>
            {a.change_age_minutes != null && <> · {duration(a.change_age_minutes)} before decision</>}
          </div>
        </div>
      ) : (
        <div className="space-y-2 rounded-[12px] border border-warn/40 bg-warn/[0.05] p-4">
          <div className="text-xs font-semibold uppercase tracking-wider text-warn">
            {a.outcome === "ranked" ? "Ranked, not confirmed" : "Abstained"} · needs review
          </div>
          {a.missing_evidence.length > 0 && (
            <ul className="list-inside list-disc text-sm text-muted">
              {a.missing_evidence.map((m) => (
                <li key={m}>missing: {m}</li>
              ))}
            </ul>
          )}
          {a.ranked.length > 0 && (
            <ol className="list-inside list-decimal font-mono text-xs">
              {a.ranked.map((c, i) => (
                <li key={i}>{candidateLabel(c)}</li>
              ))}
            </ol>
          )}
        </div>
      )}

      {(a.mechanism || a.failing_edge) && (
        <div className="text-sm">
          <span className="text-muted">How it fails: </span>
          <span className="font-mono">{a.mechanism ? (MECHANISM[a.mechanism] ?? a.mechanism) : "—"}</span>
          {a.failing_edge && (
            <>
              <span className="text-muted"> on </span>
              <span className="font-mono">{a.failing_edge.replace(" -> ", " → ")}</span>
            </>
          )}
        </div>
      )}

      <div>
        <div className="mb-1.5 text-xs font-medium text-muted">Evidence <span className="font-normal text-faint">· click a chip to open the raw record</span></div>
        <div className="flex flex-wrap gap-1.5">
          {a.evidence.length ? a.evidence.map((e, i) => <EvidenceChip key={`${e.id}-${i}`} ev={e} />) : <span className="text-muted">none</span>}
        </div>
      </div>

      <div>
        <div className="mb-1.5 text-xs font-medium text-muted">Ruled out <span className="font-normal text-faint">· other changes in the window and why they are not the cause</span></div>
        <RuledOutList items={a.ruled_out} />
      </div>
    </div>
  );
}

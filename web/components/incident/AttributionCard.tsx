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
    <div className="space-y-3">
      {attributed ? (
        <div className="space-y-1">
          <div className="text-xs font-semibold uppercase tracking-wider text-muted">
            {a.wording === "caused_by" ? "Caused by" : "Correlated with"}
          </div>
          <div className="font-mono text-base font-semibold">
            {a.object_kind}/{a.object_name}
          </div>
          <ul className="font-mono text-sm">
            {a.fields.map((f) => (
              <li key={f.field}>
                <span className="text-muted">{f.field}</span>{" "}
                <span className="text-ok">{f.previous_value}</span> → <span className="text-bad">{f.current_value}</span>
              </li>
            ))}
          </ul>
          <div className="text-sm text-muted">
            commit <span className="font-mono text-text">{a.change_event ?? "—"}</span> ·{" "}
            <span className="font-mono text-text">{shortAuthor(a.author)}</span>{" "}
            <span className={human ? "text-warn" : "text-muted"}>({a.author_type ?? "unknown"})</span>
            {a.change_age_minutes != null && <> · {duration(a.change_age_minutes)} before decision</>}
          </div>
        </div>
      ) : (
        <div className="space-y-1">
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
          <span className="text-muted">Mechanism </span>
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
        <div className="mb-1 text-xs text-muted">Evidence</div>
        <div className="flex flex-wrap gap-1.5">
          {a.evidence.length ? a.evidence.map((e, i) => <EvidenceChip key={`${e.id}-${i}`} ev={e} />) : <span className="text-muted">none</span>}
        </div>
      </div>

      <div>
        <div className="mb-1 text-xs text-muted">Ruled out</div>
        <RuledOutList items={a.ruled_out} />
      </div>
    </div>
  );
}

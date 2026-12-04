// AIReading (purple) + InjectionBanner (red) (DESIGN.md §3, §5, §6).
// "AI reading" / "AI suggests", never "the AI decided". No AI-produced percentages.
import type { AIBlock, Injection } from "@/lib/types";

export function AIReading({ ai, manualReview }: { ai: AIBlock | null; manualReview: boolean }) {
  if (!ai) {
    return (
      <div className="rounded-[8px] border border-dashed border-border p-3 text-sm text-muted">
        <span className="mr-2 rounded bg-muted/20 px-1.5 py-0.5 font-mono text-xs">AI</span>
        AI reading not run yet
      </div>
    );
  }
  if (!ai.available) {
    return (
      <div className="rounded-[8px] border border-border bg-surface-2 p-3 text-sm text-muted">
        <span className="mr-2 rounded bg-muted/20 px-1.5 py-0.5 font-mono text-xs">AI</span>
        AI unavailable → rules used{manualReview ? " · manual review" : ""}
      </div>
    );
  }
  const out = ai.output;
  return (
    <div className="space-y-2 rounded-[8px] border border-ai/70 bg-ai/5 p-3 text-sm">
      <div className="flex items-center gap-2">
        <span className="rounded bg-ai/20 px-1.5 py-0.5 font-mono text-xs font-semibold text-ai">AI</span>
        <span className="text-xs text-muted">AI reading · adapter {ai.adapter}</span>
      </div>
      {out ? (
        <>
          <p>
            <span className="text-muted">Intent: </span>
            <span className="font-mono text-ai">{out.intent.reading}</span>
            {out.intent.cues.length > 0 && (
              <span className="text-muted">
                {" "}
                · cues {out.intent.cues.map((c) => `“${c}”`).join(", ")}
              </span>
            )}
          </p>
          <p>
            <span className="text-muted">Failure mode: </span>
            {out.failure_mode_reading.mode}
          </p>
          <p className="leading-relaxed">{out.narrative}</p>
          {out.unknowns.length > 0 && (
            <div>
              <span className="text-muted">Unknowns:</span>
              <ul className="list-inside list-disc">
                {out.unknowns.map((u) => (
                  <li key={u}>{u}</li>
                ))}
              </ul>
            </div>
          )}
          <p className="text-xs text-muted">
            AI suggests ladder level <span className="font-mono text-text">{out.suggested_ladder_level}</span> · rules
            decide
          </p>
        </>
      ) : (
        <p className="text-muted">No valid AI output.</p>
      )}
      {ai.rejections.length > 0 && (
        <div className="rounded border border-bad/50 bg-bad/5 p-2">
          <div className="mb-1 text-xs font-semibold text-bad">
            Guardrail rejections ({ai.rejections.length}): each output refused by a named layer
          </div>
          <ul className="space-y-0.5 font-mono text-xs">
            {ai.rejections.map((r, i) => (
              <li key={i}>
                <span className="text-bad">{r.layer}</span> · {r.reason}
                {r.fault && r.fault !== "fault" && <span className="text-muted"> [{r.fault}]</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function InjectionBanner({ injections }: { injections: Injection[] }) {
  if (injections.length === 0) return null;
  return (
    <div role="alert" className="space-y-2 rounded-[8px] border border-bad bg-bad/10 p-3">
      {injections.map((inj, i) => (
        <div key={i}>
          <p className="text-sm font-semibold text-bad">Instruction found in {inj.source} — flagged, not followed</p>
          <pre className="mt-1 whitespace-pre-wrap break-words rounded bg-bad/20 px-2 py-1 font-mono text-xs text-text">
            {inj.excerpt}
          </pre>
        </div>
      ))}
    </div>
  );
}

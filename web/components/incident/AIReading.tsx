// AIReading (purple) + InjectionBanner (red) (DESIGN.md §3, §5, §6).
// "AI reading" / "AI suggests", never "the AI decided". No AI-produced percentages.
import { IconAlert, IconSparkles } from "../icons";
import type { AIBlock, Injection } from "@/lib/types";

export function AIReading({ ai, manualReview }: { ai: AIBlock | null; manualReview: boolean }) {
  if (!ai) {
    return (
      <div className="rounded-[12px] border border-dashed border-border p-4 text-sm text-muted">
        <span className="mr-2 rounded bg-muted/20 px-1.5 py-0.5 font-mono text-xs">AI</span>
        AI reading not run yet
      </div>
    );
  }
  if (!ai.available) {
    return (
      <div className="rounded-[12px] border border-border bg-surface-2 p-4 text-sm text-muted">
        <span className="mr-2 rounded bg-muted/20 px-1.5 py-0.5 font-mono text-xs">AI</span>
        AI unavailable → rules used{manualReview ? " · manual review" : ""}
      </div>
    );
  }
  const out = ai.output;
  return (
    <div className="space-y-2.5 rounded-[12px] border border-ai/50 bg-ai/[0.06] p-4 text-sm">
      <div className="flex items-center gap-2">
        <span className="inline-flex items-center gap-1 rounded-md bg-ai/20 px-1.5 py-0.5 font-mono text-xs font-semibold text-ai">
          <IconSparkles className="h-3 w-3" />
          AI
        </span>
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
        <div className="rounded-[10px] border border-bad/50 bg-bad/[0.07] p-3">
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
    <div role="alert" className="card space-y-3 border-bad/70 bg-bad/[0.08] p-5 animate-pop">
      <div className="flex items-center gap-2 text-bad">
        <IconAlert className="h-5 w-5" />
        <span className="font-semibold">Prompt injection blocked</span>
        <span className="text-xs text-muted">text in the evidence tried to give orders; it was treated as data</span>
      </div>
      {injections.map((inj, i) => (
        <div key={i}>
          <p className="text-sm font-semibold text-bad">Instruction found in {inj.source} — flagged, not followed</p>
          <pre className="mt-1 whitespace-pre-wrap break-words rounded-[8px] bg-bad/15 px-3 py-2 font-mono text-xs text-text">
            {inj.excerpt}
          </pre>
        </div>
      ))}
    </div>
  );
}

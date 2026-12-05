"use client";

// TrajectoryView (DESIGN.md §3): what the agent loop did, step by step, from GET /incidents/{id}/trajectory.
// Each step: tool, args digest, result, guardrail verdicts, duration, tokens. ◀ ▶ (or ← →) replay the run one
// step at a time: steps after the cursor are dimmed, so a judge can follow the agent's order of work.
import { useState } from "react";
import { getTrajectory } from "@/lib/data";
import { USE_MOCKS } from "@/lib/config";
import { int } from "@/lib/format";
import type { GuardrailVerdict, TrajectoryStep } from "@/lib/types";
import { usePoll } from "@/lib/usePoll";
import { SkeletonRows } from "../ui";

const TRAJECTORY_POLL_MS = 4000;

function verdictTone(v: string): string {
  if (v === "pass") return "border-ok/50 text-ok";
  if (v === "reject" || v === "refuse" || v === "block" || v === "fail") return "border-bad/60 bg-bad/10 text-bad";
  return "border-warn/60 text-warn";
}

function Verdicts({ items }: { items: GuardrailVerdict[] }) {
  if (!items.length) return <span className="text-xs text-muted">no guardrail on this step</span>;
  return (
    <ul className="space-y-1">
      {items.map((g, i) => (
        <li key={`${g.layer}-${i}`} className="flex flex-wrap items-baseline gap-2 text-sm">
          <span className={`rounded border px-1.5 py-0.5 font-mono text-xs ${verdictTone(g.verdict)}`}>
            {g.layer} · {g.verdict}
          </span>
          <span className="text-muted">{g.reason}</span>
        </li>
      ))}
    </ul>
  );
}

/** "+2.69 s" from the first step: the steps' own clock is wall time, not scenario time */
function offset(step: TrajectoryStep, first: TrajectoryStep): string {
  const ms = new Date(step.at).getTime() - new Date(first.at).getTime();
  return Number.isFinite(ms) ? `+${(ms / 1000).toFixed(2)} s` : "";
}

function rejected(s: TrajectoryStep): boolean {
  return s.guardrail.some((g) => g.verdict !== "pass");
}

export default function TrajectoryView({ incidentId }: { incidentId: string }) {
  const { data: steps, loading, error } = usePoll(`trajectory:${incidentId}`, () => getTrajectory(incidentId), TRAJECTORY_POLL_MS);
  // null = show the whole run; a number = replay cursor (index into steps)
  const [cursor, setCursor] = useState<number | null>(null);

  if (loading && !steps) return <SkeletonRows rows={4} />;
  if (!steps) return <p className="text-bad">Could not load the trajectory{error instanceof Error ? `: ${error.message}` : ""}.</p>;
  if (!steps.length) {
    return (
      <p className="text-muted">
        {USE_MOCKS ? "Mock data: the agent's steps exist only when the API runs the pipeline." : "No agent steps recorded yet."}
      </p>
    );
  }

  const last = steps.length - 1;
  const at = cursor === null ? last : Math.min(cursor, last);
  const replaying = cursor !== null;
  const current = steps[at];
  const totalMs = steps.reduce((n, s) => n + s.duration_ms, 0);
  const tokens = steps.reduce((n, s) => n + (s.tokens ?? 0), 0);
  const rejections = steps.filter(rejected).length;

  const go = (i: number) => setCursor(Math.max(0, Math.min(last, i)));

  return (
    <div
      className="space-y-3"
      tabIndex={0}
      aria-label="Agent trajectory, use left and right arrows to step"
      onKeyDown={(e) => {
        if (e.key === "ArrowLeft") go(at - 1);
        else if (e.key === "ArrowRight") go(at + 1);
      }}
    >
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => go(replaying ? at - 1 : 0)}
          disabled={replaying && at === 0}
          title={replaying ? "previous step" : "replay from step 1"}
          className="btn btn-sm min-w-8 font-mono"
          aria-label={replaying ? "previous step" : "replay from step 1"}
        >
          ◀
        </button>
        <span className="num min-w-24 text-center font-mono text-sm">
          step {current.step} / {steps.at(-1)!.step}
        </span>
        <button
          type="button"
          onClick={() => go(at + 1)}
          disabled={!replaying || at === last}
          title="next step"
          className="btn btn-sm min-w-8 font-mono"
          aria-label="next step"
        >
          ▶
        </button>
        {replaying ? (
          <button type="button" onClick={() => setCursor(null)} className="btn btn-ghost btn-sm text-info">
            show all
          </button>
        ) : (
          <span className="text-xs text-muted">◀ replays the run from step 1</span>
        )}
        <span className="ml-auto text-xs text-muted">
          {steps.length} steps · {int(totalMs)} ms{tokens ? ` · ${int(tokens)} tokens` : ""}
          {rejections ? <span className="text-bad"> · {rejections} rejected by a guardrail</span> : null}
        </span>
      </div>

      <ol className="space-y-1">
        {steps.map((s, i) => {
          const isCurrent = replaying && i === at;
          const future = replaying && i > at;
          const bad = rejected(s);
          return (
            <li
              key={s.step}
              className={`rounded-[10px] border px-3 py-2 transition-all duration-300 ${
                isCurrent ? "border-accent bg-accent/[0.07] shadow-[0_0_0_3px_rgb(63_182_139/0.12)]" : bad ? "border-bad/50 bg-bad/[0.04]" : "border-border hover:bg-surface-2/50"
              } ${future ? "opacity-30" : ""}`}
            >
              <button type="button" onClick={() => go(i)} className="flex w-full flex-wrap items-baseline gap-x-3 gap-y-1 text-left">
                <span className="num w-6 font-mono text-xs text-muted">{s.step}</span>
                <span className={`font-mono font-semibold ${s.tool.startsWith("reasoning") ? "text-ai" : "text-text"}`}>{s.tool}</span>
                <span className="min-w-0 flex-1 truncate text-sm text-muted">{s.result_summary}</span>
                {bad && <span className="rounded border border-bad/60 px-1 text-xs text-bad">rejected</span>}
                <span className="num font-mono text-xs text-muted">{int(s.duration_ms)} ms</span>
                <span className="font-mono text-xs text-muted">{offset(s, steps[0])}</span>
              </button>
              {(isCurrent || (!replaying && bad)) && (
                <div className="mt-2 grid gap-2 border-t border-border pt-2 text-sm animate-fade md:grid-cols-[160px_1fr]">
                  <span className="text-xs text-muted">result</span>
                  <span>{s.result_summary}</span>
                  <span className="text-xs text-muted">args digest</span>
                  <span className="font-mono text-xs">{s.args_digest}</span>
                  <span className="text-xs text-muted">guardrails</span>
                  <Verdicts items={s.guardrail} />
                  <span className="text-xs text-muted">duration · tokens</span>
                  <span className="font-mono text-xs">
                    {int(s.duration_ms)} ms · {s.tokens == null ? "—" : int(s.tokens)}
                  </span>
                </div>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

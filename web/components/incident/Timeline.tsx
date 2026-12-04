// Section 5 History (DESIGN.md §3 Timeline): vertical, one badge per actor type, event type in mono, note,
// before → after diff. Shows what the machine proposed, what a human confirmed and what the system refused.
import { dateTimeBst } from "@/lib/format";
import type { HistoryEvent } from "@/lib/types";

type ActorKind = "pipeline" | "agent" | "ai" | "human" | "other";

function actorKind(actor: string): ActorKind {
  if (actor === "pipeline") return "pipeline";
  if (actor === "agent") return "agent";
  if (actor === "ai" || actor.startsWith("ai:") || actor === "llm") return "ai";
  if (actor.startsWith("role:")) return "human";
  return "other";
}

const BADGE: Record<ActorKind, { text: string; cls: string }> = {
  pipeline: { text: "PIPE", cls: "border-border text-muted" },
  agent: { text: "AGENT", cls: "border-info/60 text-info" },
  ai: { text: "AI", cls: "border-accent/70 text-accent" },
  human: { text: "HUMAN", cls: "border-ok/60 text-ok" },
  other: { text: "SYS", cls: "border-border text-muted" },
};

/** "role:sre:tanvir" -> "sre · tanvir" */
function actorLabel(actor: string): string {
  if (!actor.startsWith("role:")) return actor;
  const [, role, ...name] = actor.split(":");
  return `${role} · ${name.join(":") || "anonymous"}`;
}

const REFUSED = new Set(["action_refused", "closure_refused", "guardrail_rejected", "incident_escalated", "verification_failed", "cause_declined", "ai_unavailable"]);
const GOOD = new Set(["incident_resolved", "recovery_verified", "action_executed"]);
const FLAG = new Set(["injection_flagged", "approval_requested", "approval_recorded", "action_replayed", "kill_switch_changed", "correction_recorded"]);

function eventTone(t: string): string {
  if (REFUSED.has(t)) return "text-bad";
  if (GOOD.has(t)) return "text-ok";
  if (FLAG.has(t)) return "text-warn";
  return "text-text";
}

function parse(json: string | null | undefined): Record<string, unknown> | null {
  if (!json) return null;
  try {
    const v = JSON.parse(json);
    return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : { value: v };
  } catch {
    return { value: json };
  }
}

const show = (v: unknown) => (v === undefined || v === null ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v));

function Diff({ before, after }: { before: Record<string, unknown> | null; after: Record<string, unknown> | null }) {
  if (!before && !after) return null;
  const keys = [...new Set([...Object.keys(before ?? {}), ...Object.keys(after ?? {})])];
  const changed = keys.filter((k) => show(before?.[k]) !== show(after?.[k]));
  if (!changed.length) return null;
  return (
    <ul className="mt-0.5 font-mono text-[11px]">
      {changed.map((k) => (
        <li key={k}>
          <span className="text-muted">{k.split(".").at(-1)}</span> <span className="text-bad">{show(before?.[k])}</span> →{" "}
          <span className="text-ok">{show(after?.[k])}</span>
        </li>
      ))}
    </ul>
  );
}

export default function Timeline({ history }: { history: HistoryEvent[] }) {
  if (!history.length) return <p className="text-muted">No events yet.</p>;
  return (
    <ol className="relative space-y-2 border-l border-border pl-4">
      {history.map((h, i) => {
        const kind = actorKind(h.actor);
        const b = BADGE[kind];
        return (
          <li key={h.id ?? i} className="relative">
            <span className="absolute -left-[21px] top-1.5 h-2 w-2 rounded-full border border-border bg-surface-2" aria-hidden />
            <div className="flex flex-wrap items-baseline gap-x-2 text-xs">
              <span className="text-muted">{dateTimeBst(h.at)}</span>
              <span className={`rounded border px-1 font-mono text-[10px] ${b.cls}`}>{b.text}</span>
              {kind !== "pipeline" && <span className="font-mono text-muted">{actorLabel(h.actor)}</span>}
              <span className={`font-mono ${eventTone(h.event_type)}`}>{h.event_type}</span>
            </div>
            {h.note && <p className="text-sm">{h.note}</p>}
            <Diff before={h.before ?? parse(h.before_json)} after={h.after ?? parse(h.after_json)} />
          </li>
        );
      })}
    </ol>
  );
}

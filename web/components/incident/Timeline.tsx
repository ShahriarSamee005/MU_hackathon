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

/** Short, readable value: long text clipped, lists and objects summarised (A's events can carry whole guard chains). */
function show(v: unknown): string {
  if (v === undefined || v === null) return "—";
  if (Array.isArray(v)) {
    if (v.every((x) => typeof x !== "object" || x === null)) return clip(v.join(", "));
    return `[${v.length} item${v.length === 1 ? "" : "s"}]`;
  }
  if (typeof v === "object") return `{${Object.keys(v).length} fields}`;
  return clip(String(v));
}
const clip = (t: string, n = 90) => (t.length > n ? `${t.slice(0, n - 1)}…` : t);
const MAX_KEYS = 5;

function Diff({ before, after, note }: { before: Record<string, unknown> | null; after: Record<string, unknown> | null; note: string | null }) {
  if (!before && !after) return null;
  const keys = [...new Set([...Object.keys(before ?? {}), ...Object.keys(after ?? {})])];
  const changed = keys.filter((k) => {
    const a = show(after?.[k]);
    return show(before?.[k]) !== a && !(note && a !== "—" && note.includes(a)); // skip what the note already says
  });
  if (!changed.length) return null;
  const shown = changed.slice(0, MAX_KEYS);
  return (
    <ul className="mt-0.5 font-mono text-[11px]">
      {shown.map((k) => {
        const had = before?.[k] !== undefined && before?.[k] !== null;
        return (
          <li key={k} className="truncate">
            <span className="text-muted">{k.split(".").at(-1)}</span>{" "}
            {had ? (
              <>
                <span className="text-bad">{show(before?.[k])}</span> → <span className="text-ok">{show(after?.[k])}</span>
              </>
            ) : (
              <span className="text-text">{show(after?.[k])}</span>
            )}
          </li>
        );
      })}
      {changed.length > MAX_KEYS && <li className="text-muted">+{changed.length - MAX_KEYS} more</li>}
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
              {(kind === "human" || kind === "other") && <span className="font-mono text-muted">{actorLabel(h.actor)}</span>}
              <span className={`font-mono ${eventTone(h.event_type)}`}>{h.event_type}</span>
            </div>
            {h.note && <p className="text-sm">{h.note}</p>}
            <Diff before={h.before ?? parse(h.before_json)} after={h.after ?? parse(h.after_json)} note={h.note} />
          </li>
        );
      })}
    </ol>
  );
}

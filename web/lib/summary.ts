// One-line incident summary for the top of the incident page (PLAN_PERSON_B B1 step 2, B4 polish):
// observe + cause + where the decision stands. Only computed numbers, never AI numbers.
// The decision part follows the lifecycle: held (who and why) → approved by X → resolved by X, or the check that
// refused and escalated. Holds an approval lifted are not "refusals" any more (A's P3 guard kinds).
import { burn, pct, shortAuthor } from "./format";
import type { GuardResult, IncidentDetail } from "./types";

const kindOf = (g: GuardResult) => (typeof g.detail?.kind === "string" ? g.detail.kind : undefined);
const str = (v: unknown) => (typeof v === "string" && v ? v : undefined);

/** The refusal that decides where the incident stands: a block/stop first (it escalates), else a hold no
 *  approval has lifted. The escalate rung is the fallback, never a refused action. */
export function firstRefusal(inc: IncidentDetail): { action: string; guard: GuardResult } | null {
  const plan = inc.plan;
  if (!plan) return null;
  const runnable = plan.actions.filter((a) => a.ladder_level !== "escalate");
  let hold: { action: string; guard: GuardResult } | null = null;
  for (const a of runnable) {
    const guards = plan.guard_results[a.action_id] ?? [];
    const lifted = guards.some((g) => g.guard === "approval" && g.verdict === "pass");
    for (const g of guards) {
      if (g.verdict !== "refuse") continue;
      const kind = kindOf(g);
      if (kind === "block" || kind === "stop") return { action: a.ladder_level, guard: g };
      if (!hold && !(kind === "hold" && lifted) && g.guard !== "approval") hold = { action: a.ladder_level, guard: g };
    }
  }
  return hold;
}

const ACTION_WORD: Record<string, string> = {
  roll_back: "Rollback",
  retry_with_backoff: "Retry",
  refresh: "Refresh",
  circuit_break: "Circuit break",
  circuit_break_single_route: "Circuit break",
  fall_back: "Fallback",
  quarantine: "Quarantine",
  open_revert_pr: "Revert PR",
};

/** "role:sre:arif" → "arif (sre)"; pipeline actors stay as they are */
function who(actor: string | undefined): string | undefined {
  if (!actor) return undefined;
  const [prefix, role, ...name] = actor.split(":");
  return prefix === "role" && role ? `${name.join(":") || "anonymous"} (${role})` : actor;
}

function lastActor(inc: IncidentDetail, type: string, decision?: string): string | undefined {
  const e = [...inc.history].reverse().find(
    (h) => h.event_type === type && (!decision || JSON.stringify(h.after ?? h.after_json ?? "").includes(decision)),
  );
  return who(e?.actor);
}

/** why a guard refused, in a few words (who / what / why, DESIGN.md §6) */
function because(inc: IncidentDetail, g: GuardResult): string {
  const d = g.detail ?? {};
  switch (g.guard) {
    case "human_recency": {
      const author = shortAuthor(str(d.author) ?? inc.attribution?.author);
      const age = typeof d.age_minutes === "number" ? ` ${Math.round(d.age_minutes)} min ago` : " recently";
      return `${author} changed it${age}`;
    }
    case "self_heal_owner":
      return `${str(d.controller) ?? "a controller"} self-heals ${str(d.path) ?? "this path"} and would undo the fix`;
    case "emergency_pattern":
      return "the change is an emergency commit";
    case "ai_intent_caution":
      return "the AI reading suggests the change was deliberate";
    case "kill_switch":
      return "kill switch on";
    default: {
      const r = g.reason.replace(/^guard: /, "");
      return r.startsWith(`${g.guard}: `) ? r.slice(g.guard.length + 2) : r;
    }
  }
}

export function oneLineSummary(inc: IncidentDetail): string {
  const o = inc.observe;
  const a = inc.attribution;
  const parts: string[] = [];

  const service = a?.failing_edge?.split(" -> ")[0] ?? inc.impact?.blast_radius?.[0];
  if (o) {
    const rate = `${pct(o.user_visible_error_rate)} (burn ${burn(o.burn.long_burn_used)})`;
    if (o.user_visible_total === 0) {
      parts.push(`${inc.status === "NO_PAGE" ? "No page: no" : "No"} request data for ${service ?? "this service"} to rate`);
    } else if (o.is_burning) {
      parts.push(`${service ? `${service} failing` : "Users failing"} ${rate}`);
    } else if (inc.status === "NO_PAGE") {
      parts.push(`No page: user-visible ${rate} is within the objective`);
    } else {
      parts.push(`${service ? `${service} at` : "Users at"} ${rate}: below the paging threshold at the current objective`);
    }
  }

  if (a && a.outcome === "attributed" && a.object_kind) {
    const f = a.fields[0];
    const verb = o?.user_visible_total === 0 ? "cause still found:" : a.wording === "caused_by" ? "caused by" : "correlated with";
    const change = f ? ` ${f.field.split(".").pop()} ${f.previous_value} → ${f.current_value}` : "";
    parts.push(`${verb} ${a.object_kind}/${a.object_name}${change}`);
  } else if (a) {
    parts.push(`cause not confirmed (${a.outcome}), needs review`);
  }

  let line = parts.length ? parts.join(o?.user_visible_total === 0 ? "; " : ", ") + "." : "";

  const refusal = firstRefusal(inc);
  const actionWord = (r: { action: string }) => ACTION_WORD[r.action] ?? r.action;
  switch (inc.status) {
    case "AWAITING_APPROVAL":
      line += refusal
        ? ` ${actionWord(refusal)} held: ${refusal.guard.guard} (${because(inc, refusal.guard)}); needs a named human's approval.`
        : " Waiting for a named human's approval.";
      break;
    case "ESCALATED": {
      const rejected = inc.ai?.rejections?.length ?? 0;
      line += refusal
        ? ` ${actionWord(refusal)} refused: ${refusal.guard.guard} (${because(inc, refusal.guard)}). Escalated to a human.`
        : rejected
          ? ` The AI's output was rejected ${rejected} time${rejected === 1 ? "" : "s"} by named guardrails. Escalated to a human.`
          : " Escalated to a human.";
      break;
    }
    case "EXECUTING":
    case "VERIFYING": {
      const by = lastActor(inc, "approval_recorded", "approve");
      line += ` Approved${by ? ` by ${by}` : ""}; ${inc.status === "EXECUTING" ? "executing" : "fix applied, verifying"}.`;
      break;
    }
    case "RESOLVED": {
      const approver = lastActor(inc, "approval_recorded", "approve");
      const closer = lastActor(inc, "incident_resolved");
      const fix = inc.plan?.actions.find((x) => x.ladder_level !== "escalate");
      const approved = approver && fix ? `${(ACTION_WORD[fix.ladder_level] ?? fix.ladder_level).toLowerCase()} approved by ${approver}, ` : "";
      line += ` Resolved: ${approved}recovery verified, closed${closer ? ` by ${closer}` : " by a human"}.`;
      break;
    }
  }

  if (!line) {
    line =
      inc.autonomy_level === "L0"
        ? `${inc.status === "DETECTED" ? "Detected. " : ""}The agent is at L0 (kill switch): it observes only and changes nothing.`
        : "Detected; the pipeline is still running.";
  }

  const n = inc.injections?.length ?? 0;
  if (n) line += ` ${n} instruction${n === 1 ? "" : "s"} found in logs or commits: flagged, not followed.`;
  return line.trim();
}

// One-line incident summary for the top of the incident page (PLAN_PERSON_B B1 step 2):
// built from status + attribution + first refusal. Only computed numbers, never AI numbers.
import { burn, pct, shortAuthor } from "./format";
import type { GuardResult, IncidentDetail } from "./types";

export function firstRefusal(inc: IncidentDetail): { action: string; guard: GuardResult } | null {
  const plan = inc.plan;
  if (!plan) return null;
  for (const a of plan.actions) {
    const g = plan.guard_results[a.action_id]?.find((r) => r.verdict === "refuse");
    if (g) return { action: a.ladder_level, guard: g };
  }
  return null;
}

const ACTION_WORD: Record<string, string> = {
  roll_back: "Rollback",
  retry_with_backoff: "Retry",
  refresh: "Refresh",
  circuit_break: "Circuit break",
  fall_back: "Fallback",
  quarantine: "Quarantine",
  escalate: "Escalation",
};

export function oneLineSummary(inc: IncidentDetail): string {
  const o = inc.observe;
  const a = inc.attribution;
  const parts: string[] = [];

  const service = a?.failing_edge?.split(" -> ")[0] ?? inc.impact?.blast_radius?.[0];
  if (o) {
    parts.push(
      o.is_burning
        ? `${service ? `${service} failing` : "Users failing"} ${pct(o.user_visible_error_rate)} (burn ${burn(o.burn.long_burn_used)})`
        : `No page: user-visible ${pct(o.user_visible_error_rate)} (burn ${burn(o.burn.long_burn_used)}) is within the objective`,
    );
  }

  if (a && a.outcome === "attributed" && a.object_kind) {
    const f = a.fields[0];
    const verb = a.wording === "caused_by" ? "caused by" : "correlated with";
    const change = f ? ` ${f.field.split(".").pop()} ${f.previous_value} → ${f.current_value}` : "";
    parts.push(`${verb} ${a.object_kind}/${a.object_name}${change}`);
  } else if (a) {
    parts.push(`cause not confirmed (${a.outcome}), needs review`);
  }

  let line = parts.join(", ") + ".";

  const refusal = firstRefusal(inc);
  if (inc.status === "ESCALATED") {
    line += " Escalated to a human.";
  } else if (refusal) {
    const verb = inc.status === "AWAITING_APPROVAL" ? "held" : "refused";
    line += ` ${ACTION_WORD[refusal.action] ?? refusal.action} ${verb}: ${refusal.guard.guard}`;
    line += refusal.guard.guard === "human_recency" && a?.author ? ` (${shortAuthor(a.author)} changed it recently).` : ".";
  } else if (inc.status === "RESOLVED") {
    line += " Resolved and closed by a human.";
  }
  return line;
}

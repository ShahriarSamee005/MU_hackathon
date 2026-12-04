"use client";

// Section 3 Decide (DESIGN.md §3–4.2): LadderPlan, SafetyChainStrip, approve / reject / edit with a rationale.
// The UI only asks; the API's safety chain decides. Every POST carries actor + role from the RoleSwitcher.
import { useState } from "react";
import { useToast } from "../Toast";
import { ops } from "@/lib/data";
import { actorString, useOperator } from "@/lib/role";
import type { GuardResult, IncidentDetail, PlannedAction, RemediationPlan } from "@/lib/types";

/** A refusal's detail.kind (A's P3 API). hold: approval lifts it · block: escalates · stop: kill switch. */
export type GuardKind = "hold" | "block" | "stop";
export const guardKind = (g: GuardResult): GuardKind | undefined => {
  const k = g.detail?.kind;
  return k === "hold" || k === "block" || k === "stop" ? k : undefined;
};

/** After approval, held guards still say "refuse"; the approval guard passing is what lifts them. */
const approvalLifted = (guards: GuardResult[]) => guards.some((g) => g.guard === "approval" && g.verdict === "pass");

const KIND_TEXT: Record<GuardKind, string> = { hold: "held", block: "blocked", stop: "stopped" };

const short = (field: string | null) => (field ? field.split(".").at(-1) : "");

/** A's reasons start with the guard name ("human_recency: ..."); the UI already shows it, so drop the prefix. */
export const reasonText = (g: GuardResult) => (g.reason.startsWith(`${g.guard}: `) ? g.reason.slice(g.guard.length + 2) : g.reason);

/** Same chain for every action? Verdicts and refusal reasons must match; pass reasons name each action's own value. */
const chainKey = (gs: GuardResult[]) =>
  JSON.stringify(gs.map((g) => [g.guard, g.verdict, g.verdict === "refuse" ? g.reason : "", guardKind(g)]));

/** Guards in the API's order (the 8 from TECHSPEC §8.2, then ai_intent_caution); refusals listed under the strip. */
export function SafetyChainStrip({ guards, merged = false }: { guards: GuardResult[]; merged?: boolean }) {
  const lifted = approvalLifted(guards);
  const refused = guards.filter((g) => g.verdict === "refuse");
  const tone = (g: GuardResult) => {
    if (g.verdict === "pass") return "border-ok/50 bg-ok/10 text-ok";
    const kind = guardKind(g);
    if (kind === "hold" && lifted) return "border-warn/50 text-warn line-through decoration-1";
    return "border-bad/70 bg-bad/15 font-semibold text-bad"; // DESIGN §3: refuse = red (hold, block, stop)
  };
  return (
    <div className="space-y-2">
      <ol className="flex flex-wrap gap-1.5" aria-label="Safety chain">
        {guards.map((g, i) => {
          const kind = guardKind(g);
          const state = g.verdict === "pass" ? "pass" : kind === "hold" && lifted ? "held, lifted by approval" : kind ? KIND_TEXT[kind] : "refused";
          return (
            <li key={`${g.guard}-${i}`} title={merged && g.verdict === "pass" ? `${g.guard}: pass for every action` : `${g.guard} (${state}): ${reasonText(g)}`} className={`rounded border px-1.5 py-0.5 font-mono text-xs ${tone(g)}`}>
              <span className="text-muted">{i + 1}</span> {g.guard} {g.verdict === "pass" ? "✔" : "✖"}
            </li>
          );
        })}
      </ol>
      {refused.length > 0 && (
        <ul className="space-y-0.5 text-sm">
          {refused.map((g, i) => {
            const kind = guardKind(g);
            const liftedHold = kind === "hold" && lifted;
            return (
              <li key={`${g.guard}-${i}`} className={liftedHold ? "text-warn" : "text-bad"}>
                ✖ <span className="font-mono">{g.guard}</span>
                {kind && <span className="ml-1 rounded border border-current px-1 text-[10px] uppercase">{liftedHold ? "lifted" : KIND_TEXT[kind]}</span>}
                : <span className={liftedHold ? "text-muted" : "text-text"}>{reasonText(g)}</span>
              </li>
            );
          })}
        </ul>
      )}
      {lifted && refused.some((g) => guardKind(g) === "hold") && (
        <p className="text-xs text-muted">{(() => { const a = guards.find((g) => g.guard === "approval"); return a ? reasonText(a) : null; })()}</p>
      )}
    </div>
  );
}

function ActionMeta({ a }: { a: PlannedAction }) {
  const chip = "rounded border border-border px-1.5 py-0.5 text-xs";
  return (
    <div className="flex flex-wrap gap-1.5 text-muted">
      <span className={`${chip} ${a.idempotency_class === "idempotent" ? "" : "border-warn/60 text-warn"}`}>
        {a.idempotency_class}
      </span>
      <span className={`${chip} ${a.reversible ? "" : "border-warn/60 text-warn"}`} title={a.reversibility_note}>
        {a.reversible ? "reversible" : "not reversible"}
      </span>
      <span className={chip}>blast radius: {a.blast_radius}</span>
      <span className={chip}>needs {a.autonomy_required}</span>
      {a.requires_approval && <span className={`${chip} border-warn/60 text-warn`}>approval required</span>}
    </div>
  );
}

export function LadderPlan({ plan }: { plan: RemediationPlan }) {
  const runnable = plan.actions.filter((a) => a.ladder_level !== "escalate");
  const strips = plan.actions.map((a) => plan.guard_results[a.action_id] ?? []);
  const ran = runnable.map((a) => plan.guard_results[a.action_id] ?? []);
  const same = ran.length > 1 && ran.every((g) => chainKey(g) === chainKey(ran[0]));
  return (
    <div className="space-y-4">
      <ol className="space-y-4">
        {plan.actions.map((a, i) => (
          <li key={a.action_id} className="space-y-2">
            <div className="flex flex-wrap items-baseline gap-x-2">
              <span className="font-mono text-muted">{i + 1}</span>
              <span className="font-mono font-semibold text-accent">{a.ladder_level}</span>
              <span className="font-mono">{a.target}</span>
              {a.field && (
                <span className="font-mono">
                  {short(a.field)} → <span className="font-semibold">{a.to_value ?? "—"}</span>
                </span>
              )}
            </div>
            {a.ladder_level === "escalate" ? (
              <p className="text-xs text-muted">Fallback rung: not executed. If the steps above are refused or fail, a human owns it.</p>
            ) : (
              <>
                <ActionMeta a={a} />
                <p className="text-xs text-muted">{a.reversibility_note}</p>
              </>
            )}
            {!same && a.ladder_level !== "escalate" && strips[i].length > 0 && <SafetyChainStrip guards={strips[i]} />}
          </li>
        ))}
      </ol>
      {same && (
        <div className="space-y-1">
          <p className="text-xs text-muted">Safety chain (same for all {ran.length} actions)</p>
          <SafetyChainStrip guards={ran[0]} merged />
        </div>
      )}
    </div>
  );
}

const PLAN_STATUS_TEXT: Record<string, string> = {
  proposed: "Proposed",
  awaiting_approval: "Held: awaiting a human decision",
  approved: "Approved",
  rejected: "Rejected",
  executed: "Executed",
  escalated: "Escalated: a human must own this",
};

export default function Decide({ inc, onChanged }: { inc: IncidentDetail; onChanged: () => void }) {
  const op = useOperator();
  const toast = useToast();
  const [rationale, setRationale] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [edits, setEdits] = useState<Record<string, string>>({});

  const plan = inc.plan;
  if (!plan) {
    return <p className="text-muted">No plan yet{inc.status === "NO_PAGE" ? ": no page, nothing to remediate." : "."}</p>;
  }
  const awaiting = inc.status === "AWAITING_APPROVAL";
  const actor = actorString(op);

  async function decide(decision: "approve" | "reject") {
    setBusy(decision);
    try {
      // no action_id: the decision covers the whole plan (A's P3 API)
      await ops.approval(inc.id, {
        plan_id: plan!.plan_id,
        decision,
        actor,
        role: op.role,
        rationale: rationale.trim(),
      });
      toast.ok(decision === "approve" ? "Approved" : "Rejected", `${plan!.plan_id} · by ${actor}`);
      setRationale("");
      onChanged();
    } catch (e) {
      toast.error(e, decision);
    } finally {
      setBusy(null);
    }
  }

  async function saveEdit() {
    const changed = plan!.actions
      .filter((a) => edits[a.action_id] !== undefined && edits[a.action_id] !== (a.to_value ?? ""))
      .map((a) => ({ ...a, to_value: edits[a.action_id] }));
    if (!changed.length) {
      setEditing(false);
      return;
    }
    setBusy("edit");
    try {
      await ops.plan(inc.id, { edit: changed, actor, role: op.role, note: rationale.trim() });
      toast.ok("Plan edited", "stored as a correction; the safety chain runs again on the new values");
      setEditing(false);
      setEdits({});
      setRationale("");
      onChanged();
    } catch (e) {
      toast.error(e, "edit plan");
    } finally {
      setBusy(null);
    }
  }

  const noRationale = rationale.trim() === "";
  const btn =
    "h-8 rounded-[8px] border px-3 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-40";

  return (
    <div className="space-y-4">
      <p className="text-xs text-muted">
        <span className="font-mono">{plan.plan_id}</span> · {PLAN_STATUS_TEXT[plan.status] ?? plan.status}
        {plan.edited_by && (
          <>
            {" "}· edited by <span className="font-mono">{plan.edited_by}</span>
            {plan.edit_note && <>: {plan.edit_note}</>}
          </>
        )}
      </p>

      <LadderPlan plan={plan} />

      {editing && (
        <div className="space-y-2 rounded-[8px] border border-border bg-surface-2 p-3">
          <p className="text-xs text-muted">Edit the value each action restores. The edit is stored as a correction.</p>
          {plan.actions
            .filter((a) => a.field)
            .map((a) => (
              <label key={a.action_id} className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-mono">
                  {a.target} {short(a.field)} →
                </span>
                <input
                  value={edits[a.action_id] ?? a.to_value ?? ""}
                  onChange={(e) => setEdits((m) => ({ ...m, [a.action_id]: e.target.value }))}
                  className="h-8 w-28 rounded border border-border bg-bg px-2 font-mono"
                />
              </label>
            ))}
        </div>
      )}

      <div className="space-y-2 border-t border-border pt-3">
        <label className="block text-xs text-muted" htmlFor="rationale">
          Rationale (required, recorded with your decision as <span className="font-mono">{actor}</span>)
        </label>
        <textarea
          id="rationale"
          value={rationale}
          onChange={(e) => setRationale(e.target.value)}
          rows={2}
          placeholder={awaiting ? "e.g. confirmed with the change author: restore the previous value" : "only needed while a decision is pending"}
          className="w-full rounded-[8px] border border-border bg-bg px-3 py-2 text-sm"
        />
        <div className="flex flex-wrap items-center gap-2">
          {editing ? (
            <>
              <button type="button" disabled={noRationale || busy !== null} onClick={saveEdit} className={`${btn} border-accent text-accent`}>
                {busy === "edit" ? "Saving…" : "Save edit"}
              </button>
              <button type="button" onClick={() => setEditing(false)} className={`${btn} border-border text-muted`}>
                Cancel
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                disabled={!awaiting || noRationale || busy !== null}
                onClick={() => decide("approve")}
                title={!awaiting ? `nothing to approve in ${inc.status}` : noRationale ? "write a rationale first" : `POST /approvals for ${plan.plan_id}`}
                className={`${btn} border-ok text-ok hover:bg-ok/10`}
              >
                {busy === "approve" ? "Approving…" : "Approve"}
              </button>
              <button
                type="button"
                disabled={!awaiting || noRationale || busy !== null}
                onClick={() => decide("reject")}
                title={!awaiting ? `nothing to reject in ${inc.status}` : noRationale ? "write a rationale first" : "reject → NEEDS_REVIEW"}
                className={`${btn} border-bad text-bad hover:bg-bad/10`}
              >
                {busy === "reject" ? "Rejecting…" : "Reject"}
              </button>
              <button
                type="button"
                disabled={!awaiting || busy !== null}
                onClick={() => setEditing(true)}
                title={awaiting ? "change the value to restore" : `plan can't be edited in ${inc.status}`}
                className={`${btn} border-border text-text hover:border-accent`}
              >
                Edit
              </button>
            </>
          )}
          {!awaiting && <span className="text-xs text-muted">No decision pending ({inc.status}).</span>}
        </div>
      </div>
    </div>
  );
}

"use client";

// Section 3 Decide (DESIGN.md §3–4.2): LadderPlan, SafetyChainStrip, approve / reject / edit with a rationale.
// The UI only asks; the API's safety chain decides. Every POST carries actor + role from the RoleSwitcher.
import { useState } from "react";
import { IconCheck, IconLock, IconX } from "../icons";
import { useToast } from "../Toast";
import { SubHead } from "../ui";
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
    if (g.verdict === "pass") return "border-ok/40 bg-ok/[0.08] text-ok";
    const kind = guardKind(g);
    if (kind === "hold" && lifted) return "border-warn/50 bg-warn/[0.06] text-warn line-through decoration-1";
    return "border-bad/70 bg-bad/15 font-semibold text-bad"; // DESIGN §3: refuse = red (hold, block, stop)
  };
  return (
    <div className="space-y-2">
      <ol className="stagger flex flex-wrap gap-1.5" aria-label="Safety chain">
        {guards.map((g, i) => {
          const kind = guardKind(g);
          const state = g.verdict === "pass" ? "pass" : kind === "hold" && lifted ? "held, lifted by approval" : kind ? KIND_TEXT[kind] : "refused";
          return (
            <li key={`${g.guard}-${i}`} style={{ "--i": i } as React.CSSProperties} title={merged && g.verdict === "pass" ? `${g.guard}: pass for every action` : `${g.guard} (${state}): ${reasonText(g)}`} className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 font-mono text-xs ${tone(g)}`}>
              <span className="text-faint">{i + 1}</span> {g.guard} {g.verdict === "pass" ? <IconCheck className="h-3.5 w-3.5" /> : <IconX className="h-3.5 w-3.5" />}
            </li>
          );
        })}
      </ol>
      {refused.length > 0 && (
        <ul className="space-y-1.5 text-sm">
          {refused.map((g, i) => {
            const kind = guardKind(g);
            const liftedHold = kind === "hold" && lifted;
            return (
              <li key={`${g.guard}-${i}`} className={`flex flex-wrap items-baseline gap-x-1.5 rounded-[10px] border px-3 py-2 ${liftedHold ? "border-warn/30 bg-warn/[0.05] text-warn" : "border-bad/40 bg-bad/[0.07] text-bad"}`}>
                <IconX className="h-3.5 w-3.5 self-center" />
                <span className="font-mono font-semibold">{g.guard}</span>
                {kind && <span className="rounded border border-current px-1 text-[10px] font-semibold uppercase">{liftedHold ? "lifted" : KIND_TEXT[kind]}</span>}
                <span className={liftedHold ? "text-muted" : "text-text"}>{reasonText(g)}</span>
              </li>
            );
          })}
        </ul>
      )}
      {lifted && refused.some((g) => guardKind(g) === "hold") && (
        <p className="text-xs text-ok">{(() => { const a = guards.find((g) => g.guard === "approval"); return a ? reasonText(a) : null; })()}</p>
      )}
    </div>
  );
}

function ActionMeta({ a }: { a: PlannedAction }) {
  const chip = "chip border-border-strong";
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
      <ol className="stagger space-y-3">
        {plan.actions.map((a, i) => (
          <li
            key={a.action_id}
            style={{ "--i": i } as React.CSSProperties}
            className={`space-y-2 rounded-[12px] border p-4 ${a.ladder_level === "escalate" ? "border-dashed border-border-strong bg-transparent" : "border-border bg-surface-2/50"}`}
          >
            <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
              <span className="flex h-6 w-6 items-center justify-center rounded-full bg-surface-3 font-mono text-xs text-muted">{i + 1}</span>
              <span className={`font-mono font-semibold ${a.ladder_level === "escalate" ? "text-muted" : "text-accent"}`}>{a.ladder_level}</span>
              <span className="font-mono text-text">{a.target}</span>
              {a.field && (
                <span className="rounded-md bg-bg px-2 py-0.5 font-mono text-sm">
                  {short(a.field)} → <span className="font-semibold text-ok">{a.to_value ?? "—"}</span>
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
        <div className="space-y-2 rounded-[12px] border border-border p-4">
          <p className="text-xs text-muted">
            <IconLock className="mr-1 inline h-3.5 w-3.5" />
            Safety chain: the same {guardsLabel(ran[0].length)} ran for all {ran.length} actions. Green passed; red refused; amber struck through = held, then lifted by approval.
          </p>
          <SafetyChainStrip guards={ran[0]} merged />
        </div>
      )}
    </div>
  );
}

const guardsLabel = (n: number) => `${n} check${n === 1 ? "" : "s"}`;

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

  return (
    <div className="space-y-6">
      <SubHead hint="Ordered from least to most drastic. The last rung is the fallback: a human owns it.">Proposed plan</SubHead>
      <p className="-mt-2 text-xs text-muted">
        <span className="font-mono text-text">{plan.plan_id}</span> · {PLAN_STATUS_TEXT[plan.status] ?? plan.status}
        {plan.edited_by && (
          <>
            {" "}· edited by <span className="font-mono">{plan.edited_by}</span>
            {plan.edit_note && <>: {plan.edit_note}</>}
          </>
        )}
      </p>

      <LadderPlan plan={plan} />

      {editing && (
        <div className="space-y-2 rounded-[12px] border border-info/40 bg-info/[0.05] p-4 animate-pop">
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
                  className="field w-32 font-mono"
                />
              </label>
            ))}
        </div>
      )}

      <div className={`space-y-3 rounded-[12px] border p-4 ${awaiting ? "border-warn/50 bg-warn/[0.05]" : "border-border"}`}>
        <SubHead hint={awaiting ? "A safety check is waiting for a named human. Your decision and rationale are recorded." : undefined}>Your decision</SubHead>
        <label className="-mt-2 block text-xs text-muted" htmlFor="rationale">
          Rationale (required, recorded with your decision as <span className="font-mono text-text">{actor}</span>)
        </label>
        <textarea
          id="rationale"
          value={rationale}
          onChange={(e) => setRationale(e.target.value)}
          rows={2}
          placeholder={awaiting ? "e.g. confirmed with the change author: restore the previous value" : "only needed while a decision is pending"}
          className="field w-full"
        />
        <div className="flex flex-wrap items-center gap-2">
          {editing ? (
            <>
              <button type="button" disabled={noRationale || busy !== null} onClick={saveEdit} className="btn btn-accent">
                {busy === "edit" ? "Saving…" : "Save edit"}
              </button>
              <button type="button" onClick={() => setEditing(false)} className="btn btn-ghost">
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
                className="btn btn-ok"
              >
                <IconCheck className="h-4 w-4" />
                {busy === "approve" ? "Approving…" : "Approve"}
              </button>
              <button
                type="button"
                disabled={!awaiting || noRationale || busy !== null}
                onClick={() => decide("reject")}
                title={!awaiting ? `nothing to reject in ${inc.status}` : noRationale ? "write a rationale first" : "reject → NEEDS_REVIEW"}
                className="btn btn-danger"
              >
                <IconX className="h-4 w-4" />
                {busy === "reject" ? "Rejecting…" : "Reject"}
              </button>
              <button
                type="button"
                disabled={!awaiting || busy !== null}
                onClick={() => setEditing(true)}
                title={awaiting ? "change the value to restore" : `plan can't be edited in ${inc.status}`}
                className="btn"
              >
                Edit values
              </button>
            </>
          )}
          {!awaiting && <span className="text-xs text-muted">No decision pending ({inc.status}).</span>}
          {awaiting && noRationale && <span className="text-xs text-warn">Write a rationale to enable Approve and Reject.</span>}
        </div>
      </div>
    </div>
  );
}

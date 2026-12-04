"use client";

// Section 4 Act + Verify (DESIGN.md §3 ActionPanel / VerifyResult, APPFLOW §5).
// Execute and Close look "not ready" with a tooltip until their precondition holds, but a click still asks the
// API: the API's refusal (APPROVAL_MISSING, NO_VERIFICATION, INVALID_TRANSITION) is shown, never pre-empted.
// Only a database outage hard-disables execution (APPFLOW §7: the API fails closed, the UI shows read-only).
// An AI outage (/health mode "degraded", ai.available false) is manual review only: execution stays available.
import { useState } from "react";
import { useHealth } from "../HealthProvider";
import { useToast } from "../Toast";
import { ops } from "@/lib/data";
import { burn, dateTimeBst } from "@/lib/format";
import { actorString, useOperator } from "@/lib/role";
import type { ActionRecord, IncidentDetail, PlannedAction, Verification } from "@/lib/types";

function Check({ label, ok }: { label: string; ok: boolean | undefined }) {
  const mark = ok === undefined ? "○" : ok ? "✔" : "✖";
  const tone = ok === undefined ? "text-muted" : ok ? "text-ok" : "text-bad";
  return (
    <div className="flex items-baseline gap-2">
      <span className={`font-mono text-lg font-semibold ${tone}`}>{mark}</span>
      <span>{label}</span>
    </div>
  );
}

export function VerifyResult({ v }: { v: Verification | null }) {
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap gap-x-8 gap-y-1">
        <Check label="Cause removed" ok={v?.cause_removed} />
        <Check label="Symptom resolved" ok={v?.symptom_resolved} />
      </div>
      {v ? (
        <p className="text-xs text-muted">
          post-action burn <span className="font-mono text-text">{burn(v.post_action_burn)}</span> · {v.note} ·{" "}
          {dateTimeBst(v.verified_at)}
        </p>
      ) : (
        <p className="text-xs text-muted">Not verified yet.</p>
      )}
    </div>
  );
}

function Diff({ before, after }: { before: Record<string, unknown>; after: Record<string, unknown> }) {
  // only what changed (A's records also repeat target and field on both sides)
  const keys = [...new Set([...Object.keys(before), ...Object.keys(after)])].filter(
    (k) => JSON.stringify(before[k]) !== JSON.stringify(after[k]),
  );
  return (
    <ul className="font-mono text-xs">
      {keys.map((k) => (
        <li key={k}>
          <span className="text-muted">{k.split(".").at(-1)}</span> <span className="text-bad">{String(before[k] ?? "—")}</span> →{" "}
          <span className="text-ok">{String(after[k] ?? "—")}</span>
        </li>
      ))}
    </ul>
  );
}

function ActionRecordLine({ r }: { r: ActionRecord }) {
  return (
    <div className="space-y-1 rounded-[8px] border border-border bg-surface-2 px-3 py-2">
      <p className="text-xs">
        <span className={r.outcome === "applied" ? "text-ok" : "text-bad"}>{r.outcome}</span>
        {r.simulated && <span className="ml-1 rounded border border-border px-1 text-muted">simulated</span>} ·{" "}
        <span className="font-mono">{r.action_id}</span> by <span className="font-mono">{r.actor}</span> · {dateTimeBst(r.executed_at)}
      </p>
      <Diff before={r.before} after={r.after} />
      <p className="truncate font-mono text-[11px] text-muted" title={r.idempotency_key}>
        key {r.idempotency_key}
      </p>
    </div>
  );
}

export default function Act({ inc, onChanged }: { inc: IncidentDetail; onChanged: () => void }) {
  const op = useOperator();
  const toast = useToast();
  const { data: health } = useHealth();
  const [busy, setBusy] = useState<string | null>(null);
  const [replay, setReplay] = useState<string | null>(null);
  const [note, setNote] = useState("");

  const plan = inc.plan;
  // the escalate rung is never executed (it is the ladder's fallback: POST /approvals decision=escalate)
  const runnable = plan ? plan.actions.filter((a) => a.ladder_level !== "escalate") : [];
  if (!plan || runnable.length === 0) {
    return <p className="text-muted">Nothing to execute{plan ? ": the plan only escalates to a human." : ": no plan."}</p>;
  }

  const actor = actorString(op);
  const done = new Set(inc.actions.map((r) => r.idempotency_key));
  const remaining = runnable.filter((a) => !done.has(a.idempotency_key));
  const executed = runnable.filter((a) => done.has(a.idempotency_key));
  const v = inc.verification;
  const recovered = !!v && v.cause_removed && v.symptom_resolved;
  const readOnly = health?.db === "down";
  const aiDown = health?.ai?.available === false;
  // one POST per action, each with that action's own key from the plan: a resubmit of the same body is a replay
  const bodyFor = (a: PlannedAction) => ({
    plan_id: plan.plan_id,
    action_id: a.action_id,
    action: a.action,
    target: a.target,
    actor,
    idempotency_key: a.idempotency_key,
  });

  async function run(name: string, fn: () => Promise<unknown>) {
    setBusy(name);
    try {
      await fn();
    } catch (e) {
      toast.error(e, name);
    } finally {
      onChanged(); // a refusal can still write history (e.g. closure_refused)
      setBusy(null);
    }
  }

  /** Execute: every action not yet run, in plan order; stops at the first refusal. */
  const execute = () =>
    run("execute", async () => {
      const todo = remaining.length ? remaining : runnable; // nothing left: ask anyway, the API answers
      for (const a of todo) {
        const rec = await ops.action(inc.id, bodyFor(a));
        if (rec.replayed) toast.info("Replay", `${a.action_id} was already applied: no second effect`);
        else toast.ok("Executed", `${a.action} ${a.target} ${a.field?.split(".").at(-1) ?? ""} → ${a.to_value ?? ""} (simulated)`);
      }
      setReplay(null);
    });

  /** Submit again: the exact same bodies for the actions already run. Expect 200 + replayed: true each. */
  const submitAgain = () =>
    run("submit again", async () => {
      const recs = [];
      for (const a of executed) recs.push(await ops.action(inc.id, bodyFor(a)));
      const replayed = recs.filter((r) => r.replayed).length;
      if (replayed === recs.length) {
        setReplay(`Replay recorded, no second effect (${replayed} action${replayed > 1 ? "s" : ""}, same idempotency key${replayed > 1 ? "s" : ""}).`);
        toast.info("Replay", "Same idempotency key: the stored result was returned, nothing ran twice.");
      } else {
        setReplay(null);
        toast.error(new Error(`${recs.length - replayed} of ${recs.length} resubmits were not marked replayed`), "submit again");
      }
    });

  const verify = () =>
    run("verify", async () => {
      const res = await ops.verify(inc.id, actor);
      const good = res.cause_removed && res.symptom_resolved;
      (good ? toast.ok : toast.info)("Verified", `cause removed ${res.cause_removed ? "✔" : "✖"} · symptom resolved ${res.symptom_resolved ? "✔" : "✖"}`);
    });

  const close = () =>
    run("close", async () => {
      await ops.close(inc.id, { actor, role: op.role, note: note.trim() });
      toast.ok("Resolved", `closed by ${actor}`);
      setNote("");
    });

  const btn = "h-8 rounded-[8px] border px-3 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-40";
  const notReady = "border-dashed border-border text-muted";
  const canExecute = inc.status === "EXECUTING" && remaining.length > 0;
  const executeTitle = readOnly
    ? "database unreachable: read-only, execution disabled"
    : remaining.length === 0
      ? "all actions executed: use Submit again to replay the same keys"
      : canExecute
        ? `POST /actions × ${remaining.length} (one per action, each with its own key)`
        : `not ready (${inc.status}): needs an approved plan; the API will refuse`;
  const closeTitle = recovered ? "close: human sign-off (POST /closure)" : "Verify first: Close needs a recovered verification; the API will refuse";

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={readOnly || busy !== null}
          onClick={execute}
          title={executeTitle}
          className={`${btn} ${canExecute ? "border-accent text-accent hover:bg-accent/10" : notReady}`}
        >
          {busy === "execute" ? "Executing…" : `Execute${runnable.length > 1 ? ` (${executed.length}/${runnable.length} done)` : ""}`}
        </button>
        <button
          type="button"
          disabled={readOnly || executed.length === 0 || busy !== null}
          onClick={submitAgain}
          title={executed.length ? "send the same request(s) again (same idempotency keys)" : "nothing executed yet"}
          className={`${btn} border-border text-text hover:border-accent`}
        >
          {busy === "submit again" ? "Submitting…" : "Submit again"}
        </button>
        <button
          type="button"
          disabled={busy !== null || inc.status !== "VERIFYING"}
          onClick={verify}
          title={inc.status === "VERIFYING" ? "POST /verification" : `verify runs after execution (now ${inc.status})`}
          className={`${btn} border-info text-info hover:bg-info/10`}
        >
          {busy === "verify" ? "Verifying…" : "Verify"}
        </button>
        <span className="mx-1 h-6 w-px bg-border" aria-hidden />
        <input
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="closing note"
          className="h-8 w-48 rounded-[8px] border border-border bg-bg px-2 text-sm"
          aria-label="Closing note"
        />
        <button
          type="button"
          disabled={busy !== null || inc.status === "RESOLVED"}
          onClick={close}
          title={inc.status === "RESOLVED" ? "already resolved" : closeTitle}
          aria-disabled={!recovered}
          className={`${btn} ${recovered ? "border-ok text-ok hover:bg-ok/10" : notReady}`}
        >
          {busy === "close" ? "Closing…" : "Close"}
        </button>
      </div>
      {readOnly ? (
        <p className="text-xs text-bad">database unreachable: read-only · execution disabled (the API fails closed)</p>
      ) : (
        aiDown && (
          <p className="text-xs text-warn">AI unavailable: rules reading, manual review · execution still goes through the safety chain</p>
        )
      )}
      {replay && (
        <p role="status" className="rounded-[8px] border border-info/60 bg-info/10 px-3 py-1.5 text-sm text-info">
          {replay}
        </p>
      )}

      {inc.actions.length > 0 && (
        <div className="space-y-2">
          {inc.actions.map((r) => (
            <ActionRecordLine key={r.idempotency_key} r={r} />
          ))}
        </div>
      )}

      <VerifyResult v={v} />
      {inc.status === "RESOLVED" && inc.budget && (
        <p className="text-sm text-ok">
          Resolved · budget consumed <span className="font-mono">{inc.budget.consumed.toLocaleString("en-US")}</span> requests (
          {inc.budget.consumed_pct}%)
        </p>
      )}
    </div>
  );
}

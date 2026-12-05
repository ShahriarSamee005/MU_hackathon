"use client";

// Section 4 Act + Verify (DESIGN.md §3 ActionPanel / VerifyResult, APPFLOW §5).
// Execute and Close look "not ready" with a tooltip until their precondition holds, but a click still asks the
// API: the API's refusal (APPROVAL_MISSING, NO_VERIFICATION, INVALID_TRANSITION) is shown, never pre-empted.
// Only a database outage hard-disables execution (APPFLOW §7: the API fails closed, the UI shows read-only).
// An AI outage (/health mode "degraded", ai.available false) is manual review only: execution stays available.
import { useState } from "react";
import { useHealth } from "../HealthProvider";
import { USE_MOCKS } from "@/lib/config";
import { IconBolt, IconCheck, IconFlag, IconRefresh, IconShield, IconX } from "../icons";
import { useToast } from "../Toast";
import { SubHead } from "../ui";
import { ops } from "@/lib/data";
import { burn, dateTimeBst } from "@/lib/format";
import { actorString, useOperator } from "@/lib/role";
import type { ActionRecord, IncidentDetail, PlannedAction, Verification } from "@/lib/types";

function Check({ label, ok }: { label: string; ok: boolean | undefined }) {
  const tone =
    ok === undefined ? "border-border-strong text-faint" : ok ? "border-ok/60 bg-ok/15 text-ok" : "border-bad/60 bg-bad/15 text-bad";
  return (
    <div className="flex items-center gap-2.5">
      <span className={`flex h-7 w-7 items-center justify-center rounded-full border-2 transition-colors duration-300 ${tone}`} aria-hidden>
        {ok === undefined ? <span className="h-1.5 w-1.5 rounded-full bg-current" /> : ok ? <IconCheck className="h-4 w-4" /> : <IconX className="h-4 w-4" />}
      </span>
      <span className={ok === undefined ? "text-muted" : "font-medium text-text"}>
        {label}
        <span className="sr-only">: {ok === undefined ? "not checked" : ok ? "yes" : "no"}</span>
      </span>
    </div>
  );
}

export function VerifyResult({ v }: { v: Verification | null }) {
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-x-8 gap-y-2">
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
    <ul className="space-y-0.5 font-mono text-sm">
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
    <div className="space-y-1.5 rounded-[12px] border border-border bg-surface-2/50 px-4 py-3 animate-pop">
      <p className="text-xs text-muted">
        <span className={`font-semibold ${r.outcome === "applied" ? "text-ok" : "text-bad"}`}>{r.outcome}</span>
        {r.simulated && <span className="chip ml-1.5 border-border-strong text-muted">simulated</span>} ·{" "}
        <span className="font-mono">{r.action_id}</span> by <span className="font-mono">{r.actor}</span> · {dateTimeBst(r.executed_at)}
      </p>
      <Diff before={r.before} after={r.after} />
      <p className="truncate font-mono text-[11px] text-faint" title={r.idempotency_key}>
        key {r.idempotency_key}
      </p>
    </div>
  );
}

export default function Act({ inc, onChanged }: { inc: IncidentDetail; onChanged: () => void }) {
  const op = useOperator();
  const toast = useToast();
  const { data: health, apiUp, loading: healthLoading } = useHealth();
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
  const dbDown = health?.db === "down";
  // API unreachable (and not just starting up): every write would fail, so say so instead of offering the button
  const apiDown = !USE_MOCKS && !healthLoading && !apiUp;
  const readOnly = dbDown || apiDown;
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

  const notReady = "btn-pending";
  const canExecute = inc.status === "EXECUTING" && remaining.length > 0;
  const executeTitle = readOnly
    ? apiDown
      ? "API unavailable: execution disabled until it is back"
      : "database unreachable: read-only, execution disabled"
    : remaining.length === 0
      ? "all actions executed: use Submit again to replay the same keys"
      : canExecute
        ? `POST /actions × ${remaining.length} (one per action, each with its own key)`
        : `not ready (${inc.status}): needs an approved plan; the API will refuse`;
  const closeTitle = recovered ? "close: human sign-off (POST /closure)" : "Verify first: Close needs a recovered verification; the API will refuse";

  const stage = (n: number, title: string, hint: string, on: boolean, children: React.ReactNode, icon: React.ReactNode) => (
    <div className={`rounded-[12px] border p-4 transition-colors duration-300 ${on ? "border-accent/50 bg-accent/[0.05]" : "border-border"}`}>
      <div className="mb-3 flex items-start gap-2.5">
        <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${on ? "bg-accent/15 text-accent" : "bg-surface-2 text-muted"}`}>{icon}</span>
        <div>
          <div className="text-sm font-semibold text-text">
            <span className="mr-1 font-mono text-faint">{n}</span>
            {title}
          </div>
          <p className="text-xs text-muted">{hint}</p>
        </div>
      </div>
      {children}
    </div>
  );

  return (
    <div className="space-y-4">
      <div className="grid gap-3 xl:grid-cols-3">
        {stage(
          1,
          "Execute the fix",
          "Runs every approved action not yet run, in order. Simulated cluster.",
          canExecute,
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={readOnly || busy !== null}
              onClick={execute}
              title={executeTitle}
              className={`btn ${canExecute ? "btn-primary" : notReady}`}
            >
              <IconBolt className="h-4 w-4" />
              {busy === "execute" ? "Executing…" : `Execute${runnable.length > 1 ? ` (${executed.length}/${runnable.length} done)` : ""}`}
            </button>
            <button
              type="button"
              disabled={readOnly || executed.length === 0 || busy !== null}
              onClick={submitAgain}
              title={executed.length ? "send the same request(s) again (same idempotency keys)" : "nothing executed yet"}
              className="btn"
            >
              <IconRefresh className="h-4 w-4" />
              {busy === "submit again" ? "Submitting…" : "Submit again"}
            </button>
          </div>,
          <IconBolt className="h-4 w-4" />,
        )}
        {stage(
          2,
          "Verify recovery",
          "Checks the cause is gone and users recovered.",
          inc.status === "VERIFYING" && !recovered,
          <button
            type="button"
            disabled={busy !== null || inc.status !== "VERIFYING"}
            onClick={verify}
            title={inc.status === "VERIFYING" ? "POST /verification" : `verify runs after execution (now ${inc.status})`}
            className={`btn ${inc.status === "VERIFYING" && !recovered ? "btn-info" : ""}`}
          >
            <IconShield className="h-4 w-4" />
            {busy === "verify" ? "Verifying…" : "Verify"}
          </button>,
          <IconShield className="h-4 w-4" />,
        )}
        {stage(
          3,
          "Close with a note",
          "A human signs off. Needs a recovered verification.",
          recovered && inc.status !== "RESOLVED",
          <div className="flex flex-wrap items-center gap-2">
            <input
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="closing note"
              className="field min-w-0 flex-1"
              aria-label="Closing note"
            />
            <button
              type="button"
              disabled={busy !== null || inc.status === "RESOLVED"}
              onClick={close}
              title={inc.status === "RESOLVED" ? "already resolved" : closeTitle}
              aria-disabled={!recovered}
              className={`btn ${recovered ? "btn-ok" : notReady}`}
            >
              <IconFlag className="h-4 w-4" />
              {busy === "close" ? "Closing…" : "Close"}
            </button>
          </div>,
          <IconFlag className="h-4 w-4" />,
        )}
      </div>
      {readOnly ? (
        <p className="rounded-[10px] border border-bad/50 bg-bad/10 px-3 py-2 text-sm text-bad">
          {apiDown
            ? "API unavailable: showing the last data · execution disabled"
            : "database unreachable: read-only · execution disabled (the API fails closed)"}
        </p>
      ) : (
        aiDown && (
          <p className="rounded-[10px] border border-warn/40 bg-warn/[0.06] px-3 py-2 text-sm text-warn">AI unavailable: rules reading, manual review · execution still goes through the safety chain</p>
        )
      )}
      {replay && (
        <p role="status" className="rounded-[10px] border border-info/60 bg-info/10 px-3 py-2 text-sm text-info animate-pop">
          {replay}
        </p>
      )}

      {inc.actions.length > 0 && (
        <div className="space-y-2">
          <SubHead hint="What changed in the simulated cluster, with each action's idempotency key.">Executed actions</SubHead>
          {inc.actions.map((r) => (
            <ActionRecordLine key={r.idempotency_key} r={r} />
          ))}
        </div>
      )}

      <div>
        <SubHead>Verification</SubHead>
        <VerifyResult v={v} />
      </div>
      {inc.status === "RESOLVED" && inc.budget && (
        <p className="rounded-[10px] border border-ok/50 bg-ok/10 px-3 py-2 text-sm text-ok animate-pop">
          Resolved · budget consumed <span className="font-mono">{inc.budget.consumed.toLocaleString("en-US")}</span> requests (
          {inc.budget.consumed_pct}%)
        </p>
      )}
    </div>
  );
}

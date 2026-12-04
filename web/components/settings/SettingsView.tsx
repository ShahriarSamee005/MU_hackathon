"use client";

// Settings (DESIGN.md §4.3): every control calls PUT /config (kill switch: POST /agent/kill-switch).
// The API recomputes every incident's burn after a config change, so an open incident shows the new burn
// without re-running (its page polls). The values live in the API's memory: a restart goes back to the yaml.
import Link from "next/link";
import { useState } from "react";
import { useConfig } from "../ConfigProvider";
import { useHealth } from "../HealthProvider";
import { useToast } from "../Toast";
import { Section, SkeletonRows } from "../ui";
import { USE_MOCKS } from "@/lib/config";
import { ops } from "@/lib/data";
import { burn } from "@/lib/format";
import { actorString, useOperator } from "@/lib/role";
import type { AutonomyLevel, ConfigPatch, ConfigUpdate, ConfigView, ReasoningAdapter } from "@/lib/types";

const OBJ_MIN = 99.0;
const OBJ_MAX = 99.99;
const OBJ_PRESETS = [99.0, 99.5, 99.9, 99.95, 99.99];
const LEVELS: AutonomyLevel[] = ["L0", "L1", "L2", "L3"];
const LEVEL_TEXT: Record<AutonomyLevel, string> = {
  L0: "observe and explain only",
  L1: "propose; a human approves every action",
  L2: "act on reversible fixes after approval",
  L3: "act on safe, reversible fixes alone",
};
const BRAINS: { id: ReasoningAdapter; label: string; note: string }[] = [
  { id: "rules", label: "rules", note: "no AI: rule-based reading, always available" },
  { id: "llm", label: "llm", note: "Groq model reads intent, logs and commits; guardrails check every output" },
  { id: "fault", label: "fault", note: "deliberately broken outputs, to show each guardrail rejecting them by name" },
];

/** 0.999 → 99.9 without float noise */
const toPct = (objective: number) => Number((objective * 100).toFixed(2));
const toObjective = (pct: number) => Number((pct / 100).toFixed(4));

function objectiveOf(cfg: ConfigView): number {
  const first = Object.values(cfg.slo.services)[0];
  return first ? first.objective : 0.999;
}

function Radio<T extends string>({
  name,
  value,
  options,
  onChange,
  disabled,
}: {
  name: string;
  value: T;
  options: { id: T; label: string }[];
  onChange: (v: T) => void;
  disabled: boolean;
}) {
  return (
    <div role="radiogroup" aria-label={name} className="inline-flex overflow-hidden rounded-[8px] border border-border">
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          role="radio"
          aria-checked={value === o.id}
          disabled={disabled}
          onClick={() => value !== o.id && onChange(o.id)}
          className={`px-3 py-1 font-mono text-sm disabled:cursor-not-allowed disabled:opacity-50 ${
            value === o.id ? "bg-accent/20 text-accent" : "bg-surface-2 text-muted hover:text-text"
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

function Row({ label, hint, children }: { label: string; hint?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="grid gap-2 border-t border-border py-3 first:border-t-0 first:pt-0 last:pb-0 md:grid-cols-[220px_1fr]">
      <div>
        <div className="font-medium">{label}</div>
        {hint && <div className="text-xs text-muted">{hint}</div>}
      </div>
      <div>{children}</div>
    </div>
  );
}

function RecomputeTable({ update }: { update: ConfigUpdate }) {
  if (USE_MOCKS) return <p className="text-xs text-muted">Mock data: the API recomputes burn; mock incidents keep their numbers.</p>;
  if (!update.recompute.length) return <p className="text-xs text-muted">No incidents to recompute yet.</p>;
  return (
    <table className="mt-2 w-full max-w-xl text-sm">
      <thead>
        <tr className="text-left text-xs text-muted">
          <th className="py-1 font-normal">Incident</th>
          <th className="py-1 text-right font-normal">SLI</th>
          <th className="py-1 text-right font-normal">Burn</th>
          <th className="py-1 text-right font-normal">State</th>
        </tr>
      </thead>
      <tbody className="font-mono">
        {update.recompute.map((r) => (
          <tr key={r.incident_id} className="border-t border-border">
            <td className="py-1">
              <Link href={`/incidents/${encodeURIComponent(r.incident_id)}`} className="text-info hover:underline">
                {r.incident_id}
              </Link>
            </td>
            <td className="num py-1">{(r.sli * 100).toFixed(2)}%</td>
            <td className={`num py-1 font-semibold ${r.is_burning ? "text-bad" : "text-ok"}`}>{burn(r.burn)}</td>
            <td className="py-1 text-right font-sans text-xs text-muted">{r.is_burning ? "burning" : "not burning"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function SettingsView() {
  const { data: cfg, loading, error, refresh } = useConfig();
  const { apiUp } = useHealth();
  const op = useOperator();
  const toast = useToast();
  const [saving, setSaving] = useState<string | null>(null);
  const [lastUpdate, setLastUpdate] = useState<{ what: string; update: ConfigUpdate } | null>(null);
  // slider position while dragging, tied to the objective it started from: once the API reports a new
  // objective (after the PUT, or from another tab) the draft no longer applies and the API value shows
  const [drag, setDrag] = useState<{ pct: number; from: number | null } | null>(null);

  const objectivePct = cfg ? toPct(objectiveOf(cfg)) : null;
  const draft = drag && drag.from === objectivePct ? drag.pct : null;

  const offline = !USE_MOCKS && !apiUp;
  const busy = saving !== null;
  const disabled = offline || busy;

  async function put(what: string, patch: ConfigPatch) {
    setSaving(what);
    try {
      const update = await ops.putConfig(patch);
      setLastUpdate({ what, update });
      toast.ok("Config updated", `${what}; ${update.recompute.length} incident(s) recomputed`);
      refresh();
    } catch (e) {
      toast.error(e, `update ${what}`);
      setDrag(null);
    } finally {
      setSaving(null);
    }
  }

  function commitObjective() {
    if (busy || draft === null || draft === objectivePct) return;
    put(`objective ${draft}%`, { objective: toObjective(draft) });
  }

  async function setKill(on: boolean) {
    setSaving("kill switch");
    try {
      await ops.killSwitch(on, actorString(op));
      if (on) toast.info("Kill switch ON", "agent is observe-only (L0); open incidents moved to L0");
      else toast.ok("Kill switch OFF", "autonomy back to the default level");
      refresh();
    } catch (e) {
      toast.error(e, "kill switch");
    } finally {
      setSaving(null);
    }
  }

  if (loading && !cfg) {
    return (
      <div className="space-y-4">
        <h1 className="text-lg font-semibold">Settings</h1>
        <Section title="Loading config">
          <SkeletonRows rows={5} />
        </Section>
      </div>
    );
  }
  if (!cfg) {
    return (
      <div className="space-y-4">
        <h1 className="text-lg font-semibold">Settings</h1>
        <Section title="Config unavailable">
          <p className="text-bad">GET /config failed{error instanceof Error ? `: ${error.message}` : ""}.</p>
        </Section>
      </div>
    );
  }

  const shown = draft ?? objectivePct ?? 99.9;
  const killOn = cfg.agent.kill_switch;
  const brain = cfg.agent.reasoning.adapter;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline gap-3">
        <h1 className="text-lg font-semibold">Settings</h1>
        <span className="text-xs text-muted">
          {USE_MOCKS
            ? "mock data: changes stay in this browser tab"
            : "held in the API's memory: restarting the API goes back to api/config/*.yaml"}
        </span>
        {saving && <span className="text-xs text-info">saving {saving}…</span>}
      </div>

      {/* KILL SWITCH first: the one control an operator must find in a hurry */}
      <section
        id="kill-switch"
        className={`flex flex-wrap items-center gap-4 rounded-[8px] border p-4 ${
          killOn ? "border-warn bg-warn/10" : "border-border bg-surface"
        }`}
      >
        <div className="flex-1">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-muted">Kill switch</h2>
          <p className="mt-1">
            {killOn ? (
              <span className="font-semibold text-warn">ON: the agent is observe-only (L0). Every execution is refused.</span>
            ) : (
              <span className="text-muted">OFF: the agent works at its normal autonomy level.</span>
            )}
          </p>
          <p className="text-xs text-muted">
            POST /agent/kill-switch as <span className="font-mono">{actorString(op)}</span>; open incidents drop to L0 and
            the change is recorded in their history.
          </p>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={killOn}
          disabled={disabled}
          onClick={() => setKill(!killOn)}
          className={`min-w-28 rounded-[8px] border px-4 py-2 font-mono text-sm font-bold disabled:cursor-not-allowed disabled:opacity-50 ${
            killOn ? "border-warn bg-warn text-bg hover:bg-warn/80" : "border-bad/70 text-bad hover:bg-bad/10"
          }`}
        >
          {killOn ? "TURN OFF" : "KILL SWITCH"}
        </button>
      </section>

      <Section title="Objective & reading">
        <Row
          label="Objective"
          hint={`error budget: ${(100 - shown).toFixed(2)}% of requests may fail over the window`}
        >
          <div className="flex flex-wrap items-center gap-3">
            <span className="font-mono text-xs text-muted">{OBJ_MIN.toFixed(1)}</span>
            <input
              type="range"
              aria-label="Objective percent"
              min={OBJ_MIN}
              max={OBJ_MAX}
              step={0.01}
              value={shown}
              disabled={disabled}
              onChange={(e) => setDrag({ pct: Number(e.target.value), from: objectivePct })}
              onPointerUp={commitObjective}
              onKeyUp={commitObjective}
              onBlur={commitObjective}
              className="w-64 accent-[var(--color-accent)]"
            />
            <span className="font-mono text-xs text-muted">{OBJ_MAX}</span>
            <span className="num min-w-16 font-mono text-lg font-semibold">{shown.toFixed(2)}%</span>
          </div>
          <div className="mt-2 flex flex-wrap gap-1">
            {OBJ_PRESETS.map((p) => (
              <button
                key={p}
                type="button"
                disabled={disabled || p === objectivePct}
                onClick={() => put(`objective ${p}%`, { objective: toObjective(p) })}
                className="rounded border border-border bg-surface-2 px-2 py-0.5 font-mono text-xs hover:border-accent disabled:cursor-not-allowed disabled:opacity-50"
              >
                {p}%
              </button>
            ))}
          </div>
        </Row>
        <Row label="Reading" hint="which fixture reading the next run uses; open incidents keep theirs">
          <Radio
            name="Reading"
            value={cfg.slo.reading}
            disabled={disabled}
            options={[
              { id: "corrected", label: "corrected" },
              { id: "original", label: "original" },
            ]}
            onChange={(v) => put(`reading ${v}`, { reading: v })}
          />
        </Row>
        <Row label="Long-window assumption" hint="what the 1h window holds before our 5 min of data">
          <Radio
            name="Long-window assumption"
            value={cfg.slo.long_window_assumption}
            disabled={disabled}
            options={[
              { id: "sustained", label: "sustained" },
              { id: "clean_prior", label: "clean prior" },
            ]}
            onChange={(v) => put(`long-window ${v}`, { long_window_assumption: v })}
          />
        </Row>
        {lastUpdate && (
          <div className="mt-3 rounded-[8px] border border-info/40 bg-info/5 p-3">
            <div className="text-xs text-info">After {lastUpdate.what}: recomputed without re-running</div>
            <RecomputeTable update={lastUpdate.update} />
          </div>
        )}
      </Section>

      <Section title="Exclusions">
        <p className="mb-2 text-xs text-muted">
          Requests these rules remove do not count against users. Turning one off puts those requests back in the SLI.
        </p>
        <ul className="space-y-2">
          {cfg.slo.exclusions.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center gap-3">
              <label className="flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={r.enabled}
                  disabled={disabled}
                  onChange={(e) =>
                    put(`exclusion ${r.id} ${e.target.checked ? "on" : "off"}`, {
                      exclusions: [{ id: r.id, enabled: e.target.checked }],
                    })
                  }
                  className="accent-[var(--color-accent)]"
                />
                <span className="font-mono">{r.id}</span>
              </label>
              <span className="font-mono text-xs text-muted">{JSON.stringify(r.match)}</span>
            </li>
          ))}
        </ul>
      </Section>

      <Section title="AI brain">
        <Radio
          name="AI brain"
          value={brain}
          disabled={disabled}
          options={BRAINS.map((b) => ({ id: b.id, label: b.label }))}
          onChange={(v) => put(`AI brain ${v}`, { reasoning_adapter: v })}
        />
        <p className="mt-2 text-sm text-muted">{BRAINS.find((b) => b.id === brain)?.note}</p>
        <p className="text-xs text-muted">Applies to the next scenario run. Rules decide; the AI only reads and can add caution.</p>
      </Section>

      <Section title="Autonomy">
        <Row label="Default level" hint="for new incidents; the kill switch forces L0">
          <div className="flex flex-wrap items-center gap-3">
            <Radio
              name="Default autonomy"
              value={cfg.agent.autonomy.default}
              disabled={disabled}
              options={LEVELS.map((l) => ({ id: l, label: l }))}
              onChange={(v) => put(`autonomy ${v}`, { autonomy: v })}
            />
            <span className="text-sm text-muted">{LEVEL_TEXT[cfg.agent.autonomy.default]}</span>
          </div>
        </Row>
        <Row label="Level each action needs" hint="from agent.yaml (read-only here)">
          <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-sm">
            {Object.entries(cfg.agent.autonomy.per_action).map(([action, level]) => (
              <span key={action}>
                {action} <span className="text-accent">{level}</span>
              </span>
            ))}
          </div>
        </Row>
      </Section>
    </div>
  );
}

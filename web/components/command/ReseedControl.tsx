"use client";

// Reseed (DESIGN.md §4.1 "Seed [20261203] [Reseed]"): POST /fixtures/reseed {seed} regenerates the fixtures with
// the organiser's generator and points NEW runs at them; existing incidents keep the data they were run on.
// The current seed comes from GET /config fixtures.seed (null = the fixtures as shipped).
import { useState } from "react";
import { useConfig } from "../ConfigProvider";
import { useHealth } from "../HealthProvider";
import { useToast } from "../Toast";
import { USE_MOCKS } from "@/lib/config";
import { ops } from "@/lib/data";

const MAX_SEED = 2 ** 31 - 1;

export default function ReseedControl() {
  const { data: cfg, refresh } = useConfig();
  const { apiUp } = useHealth();
  const toast = useToast();
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);

  const current = cfg?.fixtures?.seed ?? null;
  const seed = Number(value);
  const valid = value.trim() !== "" && Number.isInteger(seed) && seed >= 0 && seed <= MAX_SEED;
  const disabled = USE_MOCKS || !apiUp || busy;

  async function reseed() {
    if (!valid) return;
    setBusy(true);
    try {
      const r = await ops.reseed(seed);
      toast.ok(`Fixtures reseeded: seed ${r.seed}`, "new runs use the regenerated fixtures; existing incidents keep theirs");
      setValue("");
      refresh();
    } catch (e) {
      toast.error(e, `reseed ${seed}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      className="flex items-center gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        reseed();
      }}
    >
      <span className="text-xs text-muted">Seed</span>
      <span
        className="rounded border border-border bg-surface-2 px-1.5 py-0.5 font-mono text-xs"
        title={cfg?.fixtures?.dir ? `fixtures: ${cfg.fixtures.dir}` : undefined}
      >
        {current ?? "shipped"}
      </span>
      <input
        value={value}
        onChange={(e) => setValue(e.target.value.replace(/[^0-9]/g, ""))}
        inputMode="numeric"
        placeholder="new seed"
        aria-label="New fixture seed"
        disabled={disabled}
        className="h-8 w-24 rounded-[8px] border border-border bg-bg px-2 font-mono text-sm disabled:opacity-40"
      />
      <button
        type="submit"
        disabled={disabled || !valid}
        title={USE_MOCKS ? "needs the API" : "POST /fixtures/reseed: regenerate fixtures; new runs use them"}
        className="h-8 rounded-[8px] border border-border bg-surface-2 px-3 text-sm font-semibold hover:border-accent hover:text-accent disabled:cursor-not-allowed disabled:opacity-40"
      >
        {busy ? "Reseeding…" : "Reseed"}
      </button>
    </form>
  );
}

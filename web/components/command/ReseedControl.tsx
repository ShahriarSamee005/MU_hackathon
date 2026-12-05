"use client";

// Reseed (DESIGN.md §4.1 "Seed [20261203] [Reseed]"): POST /fixtures/reseed {seed} regenerates the fixtures with
// the organiser's generator and points NEW runs at them; existing incidents keep the data they were run on.
// The current seed comes from GET /config fixtures.seed (null = the fixtures as shipped).
import { useState } from "react";
import { useConfig } from "../ConfigProvider";
import { useHealth } from "../HealthProvider";
import { useToast } from "../Toast";
import { IconRefresh } from "../icons";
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
      className="flex flex-wrap items-center gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        reseed();
      }}
    >
      <span className="text-xs text-muted">Current seed</span>
      <span
        className="chip border-border-strong bg-surface-2 font-mono text-text"
        title={cfg?.fixtures?.dir ? `fixtures: ${cfg.fixtures.dir}` : undefined}
      >
        {current ?? "shipped"}
      </span>
      <input
        value={value}
        onChange={(e) => setValue(e.target.value.replace(/[^0-9]/g, ""))}
        inputMode="numeric"
        placeholder="new seed, e.g. 4242"
        aria-label="New fixture seed"
        disabled={disabled}
        className="field w-44 font-mono"
      />
      <button
        type="submit"
        disabled={disabled || !valid}
        title={USE_MOCKS ? "needs the API" : "POST /fixtures/reseed: regenerate fixtures; new runs use them"}
        className="btn"
      >
        <IconRefresh className={`h-4 w-4 ${busy ? "animate-spin-slow" : ""}`} />
        {busy ? "Reseeding…" : "Reseed"}
      </button>
    </form>
  );
}

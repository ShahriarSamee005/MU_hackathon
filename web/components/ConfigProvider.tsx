"use client";

// One GET /config poll shared by the settings page, the kill-switch banner and the incident page.
// The kill switch is not in /health, so this is where the whole UI learns it is on.
import { createContext, useContext } from "react";
import { getConfig } from "@/lib/data";
import { usePoll, type PollState } from "@/lib/usePoll";
import type { ConfigView } from "@/lib/types";

const CONFIG_POLL_MS = 4000;
const ConfigContext = createContext<PollState<ConfigView> | null>(null);

export function ConfigProvider({ children }: { children: React.ReactNode }) {
  const config = usePoll("config", getConfig, CONFIG_POLL_MS);
  return <ConfigContext.Provider value={config}>{children}</ConfigContext.Provider>;
}

export function useConfig(): PollState<ConfigView> {
  const c = useContext(ConfigContext);
  if (!c) throw new Error("useConfig outside ConfigProvider");
  return c;
}

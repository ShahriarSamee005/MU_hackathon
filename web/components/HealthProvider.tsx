"use client";

// One /health poll shared by the PlatformStrip, the scenario runner and the API-down banner.
import { createContext, useContext } from "react";
import { getHealth } from "@/lib/data";
import { usePoll, type PollState } from "@/lib/usePoll";
import type { Health } from "@/lib/types";

const HealthContext = createContext<PollState<Health> | null>(null);

export function HealthProvider({ children }: { children: React.ReactNode }) {
  const health = usePoll("health", getHealth);
  return <HealthContext.Provider value={health}>{children}</HealthContext.Provider>;
}

export function useHealth(): PollState<Health> & { apiUp: boolean } {
  const h = useContext(HealthContext);
  if (!h) throw new Error("useHealth outside HealthProvider");
  return { ...h, apiUp: !h.error && h.data?.api === "ok" };
}

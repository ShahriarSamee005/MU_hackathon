"use client";

// API down state (DESIGN.md §5): top red bar.
import { useHealth } from "./HealthProvider";
import { IconAlert } from "./icons";
import { API_URL } from "@/lib/api";
import { USE_MOCKS } from "@/lib/config";
import { hhmm } from "@/lib/format";

export default function ApiBanner() {
  const { loading, apiUp, updatedAt } = useHealth();
  if (loading || apiUp) return null;
  const tail = USE_MOCKS
    ? "showing mock data"
    : updatedAt
      ? `showing last data from ${hhmm(updatedAt)}`
      : "no data yet";
  return (
    <div role="alert" className="flex items-center justify-center gap-2 bg-bad px-4 py-2 text-center text-sm font-medium text-bg animate-fade">
      <IconAlert className="h-4 w-4" />
      <span>
        API unavailable at <span className="font-mono">{API_URL}</span> · {tail}. Actions are disabled until it is back.
      </span>
    </div>
  );
}

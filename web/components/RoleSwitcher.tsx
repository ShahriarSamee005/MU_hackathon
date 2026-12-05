"use client";

// RoleSwitcher (DESIGN.md §3): SRE · Platform · Service owner · Manager + actor name.
// Stored in localStorage; sets the actor on requests. The API checks the role, not the UI.
import { useSyncExternalStore } from "react";
import { IconUser } from "./icons";
import {
  ROLES,
  getOperator,
  getServerOperator,
  setOperator,
  subscribeOperator,
} from "@/lib/role";
import type { Role } from "@/lib/types";

export default function RoleSwitcher() {
  const op = useSyncExternalStore(subscribeOperator, getOperator, getServerOperator);

  return (
    <div
      className="flex items-center gap-2 rounded-full border border-border bg-surface/80 py-1 pl-3 pr-1 text-xs"
      title="Who you are acting as. Only SRE and Platform may approve and close; the API checks it."
    >
      <IconUser className="h-3.5 w-3.5 text-muted" />
      <label className="font-medium text-faint" htmlFor="role-select">
        Acting as
      </label>
      <select
        id="role-select"
        value={op.role}
        onChange={(e) => setOperator({ ...op, role: e.target.value as Role })}
        className="h-7 rounded-full border border-border-strong bg-surface-2 px-2 text-xs font-medium text-text transition-colors hover:border-muted"
      >
        {ROLES.map((r) => (
          <option key={r.value} value={r.value}>
            {r.label}
          </option>
        ))}
      </select>
      <input
        aria-label="Your name"
        placeholder="your name"
        value={op.name}
        onChange={(e) => setOperator({ ...op, name: e.target.value })}
        className="h-7 w-28 rounded-full border border-border-strong bg-bg px-3 font-mono text-xs text-text transition-colors placeholder:text-faint focus:border-info focus:outline-none"
      />
    </div>
  );
}

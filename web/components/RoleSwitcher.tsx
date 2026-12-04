"use client";

// RoleSwitcher (DESIGN.md §3): SRE · Platform · Service owner · Manager + actor name.
// Stored in localStorage; sets the actor on requests.
import { useSyncExternalStore } from "react";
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
    <div className="flex items-center gap-2 text-xs">
      <label className="text-muted" htmlFor="role-select">
        Role
      </label>
      <select
        id="role-select"
        value={op.role}
        onChange={(e) => setOperator({ ...op, role: e.target.value as Role })}
        className="rounded-[8px] border border-border bg-surface-2 px-2 py-1 text-text"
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
        className="w-28 rounded-[8px] border border-border bg-surface-2 px-2 py-1 font-mono text-text placeholder:text-muted"
      />
    </div>
  );
}

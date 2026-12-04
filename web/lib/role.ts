// Operator role + actor name, kept in localStorage (all access wrapped in try/catch).
import { useSyncExternalStore } from "react";
import type { Role } from "./types";

export const ROLES: { value: Role; label: string }[] = [
  { value: "sre", label: "SRE" },
  { value: "platform", label: "Platform" },
  { value: "service_owner", label: "Service owner" },
  { value: "manager", label: "Manager" },
];

export interface Operator {
  role: Role;
  name: string;
}

const KEY = "sardar.operator";
const DEFAULT_RAW = JSON.stringify({ role: "sre", name: "" } satisfies Operator);
const listeners = new Set<() => void>();

let cachedRaw: string | null = null;
let cachedValue: Operator = JSON.parse(DEFAULT_RAW);

function readRaw(): string {
  try {
    return window.localStorage.getItem(KEY) ?? DEFAULT_RAW;
  } catch {
    return DEFAULT_RAW;
  }
}

function parse(raw: string): Operator {
  try {
    const v = JSON.parse(raw) as Partial<Operator>;
    const role = ROLES.some((r) => r.value === v.role) ? (v.role as Role) : "sre";
    return { role, name: typeof v.name === "string" ? v.name : "" };
  } catch {
    return JSON.parse(DEFAULT_RAW);
  }
}

export function getOperator(): Operator {
  const raw = readRaw();
  if (raw !== cachedRaw) {
    cachedRaw = raw;
    cachedValue = parse(raw);
  }
  return cachedValue;
}

const serverOperator: Operator = JSON.parse(DEFAULT_RAW);
export function getServerOperator(): Operator {
  return serverOperator;
}

export function setOperator(next: Operator): void {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(next));
  } catch {
    // storage unavailable (private mode, quota): keep working in memory only
    cachedRaw = JSON.stringify(next);
    cachedValue = next;
  }
  listeners.forEach((l) => l());
}

export function subscribeOperator(listener: () => void): () => void {
  listeners.add(listener);
  const onStorage = (e: StorageEvent) => {
    if (e.key === KEY) listener();
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

/** Actor string for API requests, e.g. "role:sre:tanvir" (SCHEMA.md §3 events.actor). */
export function actorString(op: Operator): string {
  return `role:${op.role}:${op.name.trim() || "anonymous"}`;
}

/** Current operator in a client component; every POST sends actor + role from here (APPFLOW §4). */
export function useOperator(): Operator {
  return useSyncExternalStore(subscribeOperator, getOperator, getServerOperator);
}

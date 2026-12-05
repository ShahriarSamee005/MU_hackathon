"use client";

// Toast (DESIGN.md §3): error code + message + the key detail for that code (SCHEMA.md §4.3).
// RECENT_HUMAN_CHANGE shows author and age; APPROVAL_MISSING the approver role; NO_VERIFICATION says verify first.
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { IconAlert, IconCheck, IconInfo, IconX } from "./icons";
import { ApiError } from "@/lib/api";

type Tone = "error" | "ok" | "info";
interface ToastItem {
  id: number;
  tone: Tone;
  title: string;
  message?: string;
  detail?: string;
}

interface ToastApi {
  error: (e: unknown, context?: string) => void;
  ok: (title: string, message?: string) => void;
  info: (title: string, message?: string) => void;
}

const ToastContext = createContext<ToastApi | null>(null);

export function useToast(): ToastApi {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast outside ToastProvider");
  return ctx;
}

const str = (v: unknown) => (v === undefined || v === null || v === "" ? undefined : String(v));
const shortAuthor = (a: unknown) => str(a)?.split("@")[0];

/** The one line of detail that matters for each error code. */
export function errorDetail(code: string, d: Record<string, unknown>): string | undefined {
  switch (code) {
    case "RECENT_HUMAN_CHANGE": {
      const age = typeof d.age_minutes === "number" ? `${Math.round(d.age_minutes)} min ago` : str(d.changed_at);
      return [shortAuthor(d.author) && `changed by ${shortAuthor(d.author)}`, age, str(d.state) && `left in ${d.state}`]
        .filter(Boolean)
        .join(" · ");
    }
    case "APPROVAL_MISSING": {
      const age = typeof d.age_minutes === "number" ? `${Math.round(d.age_minutes)} min ago` : undefined;
      return [
        str(d.approver_role) && `needs approval from: ${d.approver_role}`,
        shortAuthor(d.author) && `changed by ${shortAuthor(d.author)}${age ? ` ${age}` : ""}`,
        str(d.current_status) && `status ${d.current_status}`,
      ]
        .filter(Boolean)
        .join(" · ");
    }
    case "GUARD_REFUSED":
      return [str(d.guard), str(d.reason)].filter(Boolean).join(": ") || undefined;
    case "NO_VERIFICATION":
      return `Verify first: closing needs a recovered verification${str(d.current_status) ? ` (status ${d.current_status})` : ""}.`;
    case "INVALID_TRANSITION":
      return str(d.current_status) ? `status ${d.current_status} → ${str(d.attempted) ?? "?"} is not allowed` : undefined;
    case "CONTROLLER_CONFLICT":
      return [str(d.controller) && `controller ${d.controller}`, str(d.path) && `owns ${d.path}`].filter(Boolean).join(" ");
    case "FORBIDDEN":
      if (d.guard === "autonomy") return "Kill switch is on: the agent is observe-only (L0).";
      return [str(d.required_role) && `requires role: ${d.required_role}`, str(d.role) && `you are: ${d.role}`, str(d.guard) && `guard ${d.guard}`]
        .filter(Boolean)
        .join(" · ") || undefined;
    case "NOT_FOUND":
      return str(d.id) ? `unknown id ${d.id}` : undefined;
    case "VALIDATION_ERROR":
      return Array.isArray(d.fields) ? `fields: ${d.fields.join(", ")}` : undefined;
    case "SOURCE_UNAVAILABLE":
      return str(d.source) ? `${d.source} unavailable; input preserved` : undefined;
    case "NETWORK_ERROR":
      return "API not reachable: nothing was changed.";
    default: {
      const keys = Object.keys(d);
      return keys.length ? JSON.stringify(d).slice(0, 160) : undefined;
    }
  }
}

const TONE: Record<Tone, string> = {
  error: "border-bad/60",
  ok: "border-ok/60",
  info: "border-info/60",
};
const TITLE_TONE: Record<Tone, string> = { error: "text-bad", ok: "text-ok", info: "text-info" };
const ICON: Record<Tone, React.ReactNode> = {
  error: <IconAlert className="h-4 w-4" />,
  ok: <IconCheck className="h-4 w-4" />,
  info: <IconInfo className="h-4 w-4" />,
};
const ICON_BG: Record<Tone, string> = { error: "bg-bad/15 text-bad", ok: "bg-ok/15 text-ok", info: "bg-info/15 text-info" };

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const nextId = useRef(1);
  const timers = useRef(new Map<number, ReturnType<typeof setTimeout>>());

  const dismiss = useCallback((id: number) => {
    setItems((xs) => xs.filter((x) => x.id !== id));
    clearTimeout(timers.current.get(id));
    timers.current.delete(id);
  }, []);

  const push = useCallback(
    (t: Omit<ToastItem, "id">) => {
      const id = nextId.current++;
      setItems((xs) => [...xs.slice(-3), { ...t, id }]);
      timers.current.set(id, setTimeout(() => dismiss(id), t.tone === "error" ? 10000 : 5000));
    },
    [dismiss],
  );

  useEffect(() => {
    const map = timers.current;
    return () => map.forEach((t) => clearTimeout(t));
  }, []);

  const [api] = useState<ToastApi>(() => ({
    error: (e, context) => {
      if (e instanceof ApiError) {
        push({ tone: "error", title: e.code, message: context ? `${context}: ${e.message}` : e.message, detail: errorDetail(e.code, e.detail) });
      } else {
        push({ tone: "error", title: "ERROR", message: e instanceof Error ? e.message : String(e) });
      }
    },
    ok: (title, message) => push({ tone: "ok", title, message }),
    info: (title, message) => push({ tone: "info", title, message }),
  }));

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div className="pointer-events-none fixed bottom-5 right-5 z-50 flex w-[min(26rem,calc(100vw-2.5rem))] flex-col gap-2" aria-live="polite">
        {items.map((t) => (
          <div
            key={t.id}
            role={t.tone === "error" ? "alert" : "status"}
            className={`pointer-events-auto flex gap-3 rounded-[12px] border bg-surface/95 px-3.5 py-3 text-sm shadow-[0_18px_40px_-12px_rgb(0_0_0/0.8)] backdrop-blur-xl animate-toast-in ${TONE[t.tone]}`}
          >
            <span className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${ICON_BG[t.tone]}`}>{ICON[t.tone]}</span>
            <div className="min-w-0 flex-1">
              <div className="flex items-start gap-2">
                <span className={`font-mono text-xs font-semibold ${TITLE_TONE[t.tone]}`}>{t.title}</span>
                <button
                  type="button"
                  onClick={() => dismiss(t.id)}
                  className="-mr-1 -mt-1 ml-auto rounded-md p-1 text-muted transition-colors hover:bg-surface-2 hover:text-text"
                  aria-label="Dismiss"
                >
                  <IconX className="h-3.5 w-3.5" />
                </button>
              </div>
              {t.message && <p className="mt-0.5 text-text">{t.message}</p>}
              {t.detail && <p className="mt-1 font-mono text-xs text-muted">{t.detail}</p>}
            </div>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

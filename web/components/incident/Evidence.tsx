"use client";

// EvidenceChip + drawer (DESIGN.md §3): `MET-A4 · pending_overflow 4,260` → opens raw JSON.
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { getEvidence } from "@/lib/data";
import { ApiError } from "@/lib/api";
import type { EvidenceRef } from "@/lib/types";

const KIND_TONE: Record<string, string> = {
  metric: "border-info/60 text-info",
  log: "border-info/60 text-info",
  span: "border-info/60 text-info",
  revision: "border-accent/60 text-accent",
  change_event: "border-accent/60 text-accent",
};

const OpenEvidence = createContext<(id: string) => void>(() => {});

export function EvidenceChip({ ev }: { ev: EvidenceRef }) {
  const open = useContext(OpenEvidence);
  return (
    <button
      type="button"
      onClick={() => open(ev.id)}
      title={`${ev.kind} · open raw record`}
      className={`inline-flex max-w-full items-baseline gap-1 rounded text-left border bg-surface-2 px-2 py-0.5 font-mono text-xs hover:bg-border ${KIND_TONE[ev.kind] ?? "border-border"}`}
    >
      <span className="shrink-0 whitespace-nowrap font-semibold">{ev.id}</span>
      {ev.note && <span className="text-muted">· {ev.note}</span>}
    </button>
  );
}

type Loaded = { id: string; data?: unknown; error?: string };

function Drawer({ incidentId, id, onClose }: { incidentId: string; id: string; onClose: () => void }) {
  const [loaded, setLoaded] = useState<Loaded | null>(null);

  useEffect(() => {
    let alive = true;
    getEvidence(incidentId, id).then(
      (data) => alive && setLoaded({ id, data }),
      (e) => alive && setLoaded({ id, error: e instanceof ApiError ? `${e.code}: ${e.message}` : String(e) }),
    );
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => {
      alive = false;
      window.removeEventListener("keydown", onKey);
    };
  }, [incidentId, id, onClose]);

  const current = loaded?.id === id ? loaded : null;
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/50" onClick={onClose}>
      <aside
        role="dialog"
        aria-label={`Evidence ${id}`}
        className="h-full w-full max-w-xl overflow-auto border-l border-border bg-surface p-4"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-3 flex items-center gap-2">
          <h3 className="font-mono font-semibold text-info">{id}</h3>
          <span className="text-xs text-muted">raw record</span>
          <button
            type="button"
            onClick={onClose}
            className="ml-auto rounded border border-border px-2 py-0.5 text-xs text-muted hover:text-text"
          >
            Close (Esc)
          </button>
        </div>
        {!current && <div className="h-40 animate-pulse rounded bg-surface-2" />}
        {current?.error && <p className="font-mono text-sm text-bad">{current.error}</p>}
        {current?.data !== undefined && (
          <pre className="overflow-auto rounded bg-bg p-3 font-mono text-xs leading-relaxed text-text">
            {JSON.stringify(current.data, null, 2)}
          </pre>
        )}
      </aside>
    </div>
  );
}

export function EvidenceDrawerProvider({ incidentId, children }: { incidentId: string; children: React.ReactNode }) {
  const [openId, setOpenId] = useState<string | null>(null);
  // stable, so the 2 s poll re-render does not refetch the open record
  const close = useCallback(() => setOpenId(null), []);
  return (
    <OpenEvidence.Provider value={setOpenId}>
      {children}
      {openId && <Drawer incidentId={incidentId} id={openId} onClose={close} />}
    </OpenEvidence.Provider>
  );
}

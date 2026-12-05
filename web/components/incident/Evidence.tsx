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
      className={`inline-flex max-w-full items-baseline gap-1 rounded-md border bg-surface-2 px-2 py-1 text-left font-mono text-xs transition-all duration-150 hover:-translate-y-px hover:bg-surface-3 active:scale-[0.97] ${KIND_TONE[ev.kind] ?? "border-border"}`}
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
    <div className="fixed inset-0 z-40 flex justify-end bg-black/55 backdrop-blur-sm animate-fade" onClick={onClose}>
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={`Evidence ${id}`}
        className="h-full w-full max-w-xl overflow-auto border-l border-border-strong bg-surface p-5 shadow-[-24px_0_60px_-20px_rgb(0_0_0/0.8)] animate-slide-in"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-center gap-2">
          <div>
            <div className="eyebrow">Evidence · raw record</div>
            <h3 className="font-mono text-lg font-semibold text-info">{id}</h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            autoFocus
            className="btn btn-sm ml-auto"
          >
            Close (Esc)
          </button>
        </div>
        {!current && <div className="skeleton h-40" />}
        {current?.error && <p className="font-mono text-sm text-bad">{current.error}</p>}
        {current?.data !== undefined && (
          <pre className="overflow-auto rounded-[10px] border border-border bg-bg p-4 font-mono text-xs leading-relaxed text-text animate-fade">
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

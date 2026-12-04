// Small shared UI pieces: Card, Section, SeverityBadge, StatusPill, Skeleton (DESIGN.md §3, §5).
import type { IncidentStatus, Severity } from "@/lib/types";

export function Card({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <div className={`rounded-[8px] border border-border bg-surface p-4 ${className}`}>{children}</div>;
}

export function Section({
  title,
  right,
  children,
}: {
  title: string;
  right?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="rounded-[8px] border border-border bg-surface">
      <header className="flex items-center gap-3 border-b border-border px-4 py-2">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-muted">{title}</h2>
        {right && <div className="ml-auto">{right}</div>}
      </header>
      <div className="p-4">{children}</div>
    </section>
  );
}

const SEV_CLASS: Record<Severity, string> = {
  "SEV-1": "bg-bad/15 text-bad border-bad/60",
  "SEV-2": "bg-warn/15 text-warn border-warn/60",
  "SEV-3": "bg-surface-2 text-muted border-border",
  UNATTRIBUTED: "bg-transparent text-muted border-muted border-dashed",
};

export function SeverityBadge({ severity }: { severity: Severity | null | undefined }) {
  const s = severity ?? "UNATTRIBUTED";
  return (
    <span className={`inline-block rounded border px-1.5 py-0.5 font-mono text-xs font-semibold ${SEV_CLASS[s]}`}>
      {s}
    </span>
  );
}

const STATUS_CLASS: Record<IncidentStatus, string> = {
  DETECTED: "border-bad/60 text-bad",
  ATTRIBUTING: "border-info/60 text-info",
  ATTRIBUTED: "border-info/60 text-info",
  NEEDS_REVIEW: "border-warn/60 text-warn",
  PLANNING: "border-info/60 text-info",
  AWAITING_APPROVAL: "border-warn/60 bg-warn/10 text-warn",
  EXECUTING: "border-accent/60 text-accent",
  VERIFYING: "border-accent/60 text-accent",
  RESOLVED: "border-ok/60 bg-ok/10 text-ok",
  ESCALATED: "border-bad text-bad",
  NO_PAGE: "border-border text-muted",
};

export function StatusPill({ status }: { status: IncidentStatus }) {
  return (
    <span
      className={`inline-block rounded-full border px-2 py-0.5 font-mono text-xs ${STATUS_CLASS[status] ?? "border-border text-muted"}`}
    >
      {status}
    </span>
  );
}

export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  return <div className={`animate-pulse rounded bg-surface-2 ${className}`} />;
}

export function SkeletonRows({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-2" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-6 w-full" />
      ))}
    </div>
  );
}

/** label: value pair in mono */
export function Stat({ label, value, tone }: { label: string; value: React.ReactNode; tone?: string }) {
  return (
    <span className="inline-flex items-baseline gap-1">
      <span className="text-xs text-muted">{label}</span>
      <span className={`font-mono tabular-nums ${tone ?? ""}`}>{value}</span>
    </span>
  );
}

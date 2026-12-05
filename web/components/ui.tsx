// Shared UI pieces: Card, Section, SeverityBadge, StatusPill, Skeleton, Stat (DESIGN.md §3, §5).
// Status and severity keep their exact SCHEMA codes; a plain-language label sits beside them.
import type { IncidentStatus, Severity } from "@/lib/types";

export function Card({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <div className={`card p-5 ${className}`}>{children}</div>;
}

/**
 * A page section. `step` shows a numbered badge, `title` is the plain-language heading, `subtitle` the
 * one-line explanation of what the section is for (the technical term lives there too).
 */
export function Section({
  title,
  subtitle,
  step,
  icon,
  id,
  right,
  children,
  className = "",
  style,
}: {
  title: string;
  subtitle?: React.ReactNode;
  step?: number | string;
  icon?: React.ReactNode;
  id?: string;
  right?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  style?: React.CSSProperties;
}) {
  return (
    <section id={id} className={`card animate-rise ${className}`} style={style} aria-labelledby={id ? `${id}-title` : undefined}>
      <header className="flex flex-wrap items-start gap-x-4 gap-y-2 border-b border-border px-5 py-4">
        <div className="flex min-w-0 flex-1 items-start gap-3">
          {(step !== undefined || icon) && (
            <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-[10px] border border-border-strong bg-surface-2 text-accent">
              {step !== undefined ? <span className="font-mono text-sm font-semibold">{step}</span> : icon}
            </span>
          )}
          <div className="min-w-0">
            <h2 id={id ? `${id}-title` : undefined} className="text-base font-semibold leading-tight text-text">
              {title}
            </h2>
            {subtitle && <p className="mt-0.5 text-[13px] leading-snug text-muted">{subtitle}</p>}
          </div>
        </div>
        {right && <div className="ml-auto flex items-center self-center">{right}</div>}
      </header>
      <div className="p-5">{children}</div>
    </section>
  );
}

/** Small labelled block inside a section: "WHICH REQUESTS COUNT" + content. */
export function SubHead({ children, hint }: { children: React.ReactNode; hint?: React.ReactNode }) {
  return (
    <div className="mb-3">
      <h3 className="eyebrow">{children}</h3>
      {hint && <p className="mt-0.5 text-xs text-faint">{hint}</p>}
    </div>
  );
}

const SEV_CLASS: Record<Severity, string> = {
  "SEV-1": "bg-bad/15 text-bad border-bad/60",
  "SEV-2": "bg-warn/15 text-warn border-warn/60",
  "SEV-3": "bg-surface-2 text-muted border-border-strong",
  UNATTRIBUTED: "bg-transparent text-muted border-muted border-dashed",
};

const SEV_HINT: Record<Severity, string> = {
  "SEV-1": "highest severity: many users affected",
  "SEV-2": "serious: some users affected",
  "SEV-3": "minor",
  UNATTRIBUTED: "no severity: cause not attributed",
};

export function SeverityBadge({ severity }: { severity: Severity | null | undefined }) {
  const s = severity ?? "UNATTRIBUTED";
  return (
    <span title={SEV_HINT[s]} className={`inline-flex items-center rounded-md border px-1.5 py-0.5 font-mono text-[11px] font-semibold ${SEV_CLASS[s]}`}>
      {s}
    </span>
  );
}

type Tone = "bad" | "info" | "warn" | "accent" | "ok" | "muted";

/** Plain-language label, tone and one-line meaning for each SCHEMA status. */
export const STATUS_INFO: Record<IncidentStatus, { label: string; tone: Tone; hint: string }> = {
  DETECTED: { label: "Detected", tone: "bad", hint: "Sardar opened the incident" },
  ATTRIBUTING: { label: "Finding the cause", tone: "info", hint: "matching the failure to a recent change" },
  ATTRIBUTED: { label: "Cause found", tone: "info", hint: "the change behind the failure is known" },
  NEEDS_REVIEW: { label: "Needs review", tone: "warn", hint: "cause not confirmed or the plan was rejected" },
  PLANNING: { label: "Planning a fix", tone: "info", hint: "building the fix ladder and running the safety checks" },
  AWAITING_APPROVAL: { label: "Waiting for approval", tone: "warn", hint: "a safety check holds the fix until a named human approves" },
  EXECUTING: { label: "Approved: execute", tone: "accent", hint: "approved; the fix can be applied" },
  VERIFYING: { label: "Fix applied: verify", tone: "accent", hint: "check that the cause is gone and users recovered" },
  RESOLVED: { label: "Resolved", tone: "ok", hint: "verified and closed by a human" },
  ESCALATED: { label: "Escalated to a human", tone: "bad", hint: "Sardar refused to act; a person owns it now" },
  NO_PAGE: { label: "No page needed", tone: "muted", hint: "real users are within the objective" },
};

const TONE_PILL: Record<Tone, string> = {
  bad: "border-bad/50 bg-bad/10 text-bad",
  info: "border-info/50 bg-info/10 text-info",
  warn: "border-warn/60 bg-warn/10 text-warn",
  accent: "border-accent/60 bg-accent/10 text-accent",
  ok: "border-ok/60 bg-ok/10 text-ok",
  muted: "border-border-strong bg-surface-2 text-muted",
};
export const TONE_TEXT: Record<Tone, string> = {
  bad: "text-bad",
  info: "text-info",
  warn: "text-warn",
  accent: "text-accent",
  ok: "text-ok",
  muted: "text-muted",
};
export const TONE_DOT: Record<Tone, string> = {
  bad: "bg-bad",
  info: "bg-info",
  warn: "bg-warn",
  accent: "bg-accent",
  ok: "bg-ok",
  muted: "bg-faint",
};

/** Status: plain label + live dot; the SCHEMA code is shown with `code` (or in the tooltip). */
export function StatusPill({ status, code = false }: { status: IncidentStatus; code?: boolean }) {
  const info = STATUS_INFO[status] ?? { label: status, tone: "muted" as Tone, hint: "" };
  const live = info.tone === "warn" || info.tone === "accent" || status === "DETECTED";
  return (
    <span
      title={`${status}: ${info.hint}`}
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-medium ${TONE_PILL[info.tone]}`}
    >
      <span className="relative flex h-1.5 w-1.5">
        {live && <span className={`absolute inset-0 rounded-full animate-pulse-ring ${TONE_DOT[info.tone]}`} />}
        <span className={`relative h-1.5 w-1.5 rounded-full ${TONE_DOT[info.tone]}`} />
      </span>
      {info.label}
      {code && <span className="font-mono text-[10px] opacity-70">{status}</span>}
    </span>
  );
}

export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  return <div className={`skeleton ${className}`} />;
}

export function SkeletonRows({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-2" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-7 w-full" />
      ))}
    </div>
  );
}

/** label over value, for metric rows */
export function Stat({ label, value, tone }: { label: string; value: React.ReactNode; tone?: string }) {
  return (
    <span className="inline-flex flex-col">
      <span className="text-[11px] text-muted">{label}</span>
      <span className={`font-mono text-sm font-semibold tabular-nums ${tone ?? "text-text"}`}>{value}</span>
    </span>
  );
}

/** A labelled field in a header row: tiny label over a value. */
export function Meta({ label, children, title }: { label: string; children: React.ReactNode; title?: string }) {
  return (
    <div className="min-w-0" title={title}>
      <div className="text-[11px] font-medium text-faint">{label}</div>
      <div className="mt-0.5 flex items-center gap-1.5 text-sm">{children}</div>
    </div>
  );
}

/** Empty state with an icon and a short instruction. */
export function Empty({ icon, title, children }: { icon?: React.ReactNode; title: string; children?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-4 py-10 text-center animate-fade">
      {icon && <div className="flex h-11 w-11 items-center justify-center rounded-full border border-border bg-surface-2 text-muted">{icon}</div>}
      <p className="font-medium text-text">{title}</p>
      {children && <div className="max-w-md text-sm text-muted">{children}</div>}
    </div>
  );
}

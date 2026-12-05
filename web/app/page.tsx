"use client";

// Command Center (DESIGN.md §4.1, APPFLOW.md §3): what Sardar is, how to use it, then run → follow → budget.
import Link from "next/link";
import BudgetStrip from "@/components/command/BudgetStrip";
import IncidentList from "@/components/command/IncidentList";
import ReseedControl from "@/components/command/ReseedControl";
import ScenarioRunner from "@/components/command/ScenarioRunner";
import {
  IconArrowRight,
  IconBolt,
  IconEye,
  IconFlag,
  IconGauge,
  IconPlay,
  IconRefresh,
  IconShield,
  IconTarget,
} from "@/components/icons";
import Glass from "@/components/shell/Glass";
import { Section, STATUS_INFO, TONE_TEXT } from "@/components/ui";
import { getIncidents } from "@/lib/data";
import type { IncidentStatus, IncidentSummary } from "@/lib/types";
import { usePoll } from "@/lib/usePoll";

const HOW = [
  { icon: IconPlay, title: "Run a scenario", text: "Replay a recorded outage. Sardar opens an incident." },
  { icon: IconEye, title: "Read what it found", text: "Real user impact, the exact change that caused it, the evidence." },
  { icon: IconShield, title: "Decide on the fix", text: "Safety checks hold risky fixes. A named human approves or rejects." },
  { icon: IconBolt, title: "Execute, verify, close", text: "Apply the fix (simulated), confirm recovery, sign off." },
];

function Kpi({ label, value, hint, status, i }: { label: string; value: number | string; hint: string; status?: IncidentStatus; i: number }) {
  const tone = status ? TONE_TEXT[STATUS_INFO[status].tone] : "text-text";
  return (
    <div className="card p-4" style={{ "--i": i } as React.CSSProperties} title={hint}>
      <div className="text-xs text-muted">{label}</div>
      <div className={`mt-1 font-mono text-2xl font-semibold tabular-nums ${value ? tone : "text-faint"}`}>{value}</div>
      <div className="mt-0.5 text-[11px] text-faint">{hint}</div>
    </div>
  );
}

function counts(list: IncidentSummary[] | undefined) {
  const by = (s: IncidentStatus) => (list ?? []).filter((i) => i.status === s).length;
  return {
    total: list?.length ?? 0,
    waiting: by("AWAITING_APPROVAL"),
    escalated: by("ESCALATED"),
    resolved: by("RESOLVED"),
    noPage: by("NO_PAGE"),
  };
}

export default function CommandCenterPage() {
  const { data: incidents, loading, error } = usePoll("incidents", getIncidents);
  const c = counts(incidents);
  const firstWaiting = incidents?.find((i) => i.status === "AWAITING_APPROVAL");

  return (
    <div className="space-y-6">
      {/* Intro + how it works */}
      <div className="grid gap-6 lg:grid-cols-[1.1fr_1fr] lg:items-end">
        <div className="animate-rise">
          <p className="eyebrow text-accent">Command Center</p>
          <h1 className="mt-2 text-3xl font-semibold leading-tight tracking-tight text-text sm:text-[34px]">
            Find what broke. Prove it.
            <br />
            <span className="text-muted">Fix it only when it is safe.</span>
          </h1>
          <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-muted">
            Sardar is a bounded AI incident commander for the Kolapata Pay payments platform. It measures what real
            users see, finds the exact config change behind a failure, and refuses to act when a safety check says no.
          </p>
          <div className="mt-5 flex flex-wrap items-center gap-3">
            <Glass radius={12}>
              <a href="#scenarios" className="flex items-center gap-2 px-4 py-2 text-sm font-semibold text-text">
                <IconPlay className="h-4 w-4 text-accent" /> Start with a scenario
              </a>
            </Glass>
            {firstWaiting && (
              <Link href={`/incidents/${encodeURIComponent(firstWaiting.id)}`} className="btn btn-accent animate-pop">
                {firstWaiting.id} needs your approval <IconArrowRight className="h-4 w-4" />
              </Link>
            )}
          </div>
        </div>

        <ol className="stagger grid gap-2 sm:grid-cols-2" aria-label="How it works">
          {HOW.map((h, i) => {
            const Icon = h.icon;
            return (
              <li key={h.title} className="card flex gap-3 p-3.5" style={{ "--i": i } as React.CSSProperties}>
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[9px] bg-accent/10 text-accent">
                  <Icon className="h-4 w-4" />
                </span>
                <div>
                  <div className="text-[13px] font-semibold text-text">
                    <span className="mr-1 font-mono text-faint">{i + 1}</span>
                    {h.title}
                  </div>
                  <p className="text-xs leading-snug text-muted">{h.text}</p>
                </div>
              </li>
            );
          })}
        </ol>
      </div>

      {/* Live counts */}
      <div className="stagger grid grid-cols-2 gap-3 md:grid-cols-5" aria-label="Incident counts">
        <Kpi i={0} label="Incidents" value={c.total} hint="opened in this run of the API" />
        <Kpi i={1} label="Waiting for approval" value={c.waiting} hint="need a named human's decision" status="AWAITING_APPROVAL" />
        <Kpi i={2} label="Escalated" value={c.escalated} hint="Sardar refused; a human owns them" status="ESCALATED" />
        <Kpi i={3} label="Resolved" value={c.resolved} hint="verified and closed" status="RESOLVED" />
        <Kpi i={4} label="No page needed" value={c.noPage} hint="users within the objective" />
      </div>

      <Section
        id="scenarios"
        icon={<IconPlay className="h-4 w-4" />}
        title="Run a scenario"
        subtitle="Each run is a fresh replay of a recorded outage: a new incident with the fault back in place. Earlier runs and their fixes are kept; open them from “Latest run” or the Incidents list."
      >
        <ScenarioRunner incidents={incidents} />
      </Section>

      <Section
        id="incidents"
        icon={<IconFlag className="h-4 w-4" />}
        title="Incidents"
        subtitle="Every incident Sardar has opened, newest first. Click a row to see the evidence and decide."
        right={error && incidents ? <span className="chip border-warn/60 text-warn">refresh failed · showing last data</span> : null}
      >
        {error && !incidents ? <p className="text-bad">Could not load incidents.</p> : <IncidentList incidents={incidents} loading={loading} />}
      </Section>

      <div className="grid gap-6 lg:grid-cols-[1.6fr_1fr]">
        <Section
          id="budget"
          icon={<IconGauge className="h-4 w-4" />}
          title="Error budget"
          subtitle="How much failure each service may still afford this window, and which incidents used it."
        >
          <BudgetStrip incidents={incidents} />
        </Section>
        <Section
          id="test-data"
          icon={<IconRefresh className="h-4 w-4" />}
          title="Test data"
          subtitle="Regenerate the fixtures with a new seed to show nothing is hard-coded. Existing incidents keep their data."
        >
          <ReseedControl />
        </Section>
      </div>

      <p className="text-center text-xs text-faint">
        <IconTarget className="mr-1 inline h-3.5 w-3.5" />
        Tip: change who you are acting as at the top right. Only SRE and Platform may approve and close.
      </p>
    </div>
  );
}

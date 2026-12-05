"use client";

// Incident page (DESIGN.md §4.2): header with progress, one-line summary + what to do next, then
// 1 Observe, 2 Attribute, 3 Decide, 4 Act + Verify, 5 History, 6 Trajectory (the agent loop's steps, replayable).
// Polls GET /incidents/{id}; every write refreshes at once.
import Link from "next/link";
import Act from "./Act";
import { AIReading, InjectionBanner } from "./AIReading";
import AttributionCard from "./AttributionCard";
import BurnGauge from "./BurnGauge";
import Decide from "./Decide";
import { EvidenceDrawerProvider } from "./Evidence";
import ExclusionWaterfall from "./ExclusionWaterfall";
import { Lifecycle, NextStep, SECTIONS, SectionNav } from "./Guide";
import TierTable from "./TierTable";
import Timeline from "./Timeline";
import TrajectoryView from "./TrajectoryView";
import { SCENARIO_COPY, useScenarioTitles } from "../command/scenarios";
import { IconArrowLeft, IconSparkles } from "../icons";
import { Meta, Section, SeverityBadge, Skeleton, SkeletonRows, Stat, StatusPill, SubHead } from "../ui";
import { ApiError } from "@/lib/api";
import { getIncident } from "@/lib/data";
import { budgetPct, burn, dateTimeBst, hhmm, int, pct } from "@/lib/format";
import { oneLineSummary } from "@/lib/summary";
import type { IncidentDetail, ObserveResult } from "@/lib/types";
import { usePoll } from "@/lib/usePoll";

const AUTONOMY_TEXT: Record<string, string> = {
  L0: "observe and explain only",
  L1: "propose; a human approves every action",
  L2: "act on reversible fixes after approval",
  L3: "act on safe, reversible fixes alone",
};

function ObserveExtras({ o }: { o: ObserveResult }) {
  const items: React.ReactNode[] = [];
  // TECHSPEC §5: canary_health = canary errors / canary total (an error rate)
  if (o.canary_health != null)
    items.push(
      <Stat key="c" label="canary error rate" value={pct(o.canary_health)} tone={o.canary_health > 0 ? "text-bad" : "text-ok"} />,
    );
  if (o.shed_rate != null) items.push(<Stat key="s" label="shed rate" value={pct(o.shed_rate)} />);
  if (o.retry) {
    items.push(<Stat key="r1" label="failed attempts" value={pct(o.retry.failed_attempt_rate)} />);
    items.push(<Stat key="r2" label="attempts / failed req" value={o.retry.attempts_per_failed_request} />);
    items.push(<Stat key="r3" label="load amplification" value={`${o.retry.load_amplification}×`} />);
  }
  if (o.metric_path_error_rate != null) items.push(<Stat key="m" label="metric path" value={pct(o.metric_path_error_rate)} />);
  return items.length ? (
    <div className="mt-4 rounded-[12px] border border-border bg-surface-2/50 p-3">
      <div className="eyebrow mb-2">Other signals</div>
      <div className="flex flex-wrap gap-x-6 gap-y-2">{items}</div>
    </div>
  ) : null;
}

function Header({ inc, title }: { inc: IncidentDetail; title: string }) {
  return (
    <div className="card p-5 animate-rise">
      <div className="flex flex-wrap items-start gap-x-6 gap-y-4">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm font-semibold text-info">{inc.id}</span>
            <span className="text-faint">·</span>
            <span className="text-sm text-muted">
              Scenario <span className="font-mono text-text">{inc.scenario_id}</span>
            </span>
          </div>
          <h1 className="mt-1 text-2xl font-semibold leading-tight tracking-tight text-text">{title}</h1>
        </div>
        <div className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3 lg:grid-cols-6">
          <Meta label="Status">
            <StatusPill status={inc.status} code />
          </Meta>
          <Meta label="Severity">
            <SeverityBadge severity={inc.severity} />
          </Meta>
          <Meta label="Autonomy" title={AUTONOMY_TEXT[inc.autonomy_level] ?? undefined}>
            <span className="font-mono font-semibold">{inc.autonomy_level}</span>
          </Meta>
          <Meta label="Reading" title="which telemetry reading this incident was run on">
            <span className="font-mono">{inc.reading}</span>
          </Meta>
          <Meta label="Decision time">
            <span className="text-xs">{dateTimeBst(inc.decision_time)}</span>
          </Meta>
          <Meta label="Review">
            {inc.manual_review ? (
              <span className="chip border-warn/60 bg-warn/10 text-warn">manual review</span>
            ) : (
              <span className="text-xs text-muted">not needed</span>
            )}
          </Meta>
        </div>
      </div>
      <div className="mt-5 border-t border-border pt-4">
        <Lifecycle inc={inc} />
      </div>
    </div>
  );
}

function Placeholder({ text }: { text: string }) {
  return <p className="text-muted">{text}</p>;
}

export default function IncidentView({ id }: { id: string }) {
  const { data: inc, error, loading, updatedAt, refresh } = usePoll(`incident:${id}`, () => getIncident(id));
  const titles = useScenarioTitles();

  if (loading && !inc) {
    return (
      <div className="space-y-4" aria-busy="true">
        <Skeleton className="h-5 w-40" />
        <Skeleton className="h-40 w-full" />
        <div className="grid gap-4 lg:grid-cols-2">
          <Skeleton className="h-28 w-full" />
          <Skeleton className="h-28 w-full" />
        </div>
        <SkeletonRows rows={6} />
      </div>
    );
  }
  if (!inc) {
    const notFound = error instanceof ApiError && error.code === "NOT_FOUND";
    return (
      <div className="card space-y-2 p-6">
        <h1 className="font-mono text-lg font-semibold">{id}</h1>
        <p className={notFound ? "text-warn" : "text-bad"}>
          {notFound ? `No incident ${id}.` : "Could not load this incident."}{" "}
          <Link href="/" className="text-info hover:underline">
            Back to Command Center
          </Link>
        </p>
      </div>
    );
  }

  const o = inc.observe;
  const title = titles[inc.scenario_id] ?? SCENARIO_COPY[inc.scenario_id]?.title ?? `Incident ${inc.id}`;
  const sec = Object.fromEntries(SECTIONS.map((s) => [s.id, s]));
  return (
    <EvidenceDrawerProvider incidentId={inc.id}>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center gap-3">
          <Link href="/" className="btn btn-ghost btn-sm -ml-2">
            <IconArrowLeft className="h-4 w-4" /> Command Center
          </Link>
          {error ? (
            <span className="chip border-warn/60 text-warn">refresh failed · showing data from {updatedAt ? hhmm(updatedAt) : "earlier"}</span>
          ) : (
            <span className="text-xs text-faint">updates live</span>
          )}
        </div>

        <Header inc={inc} title={title} />

        <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
          <div className="card relative overflow-hidden p-5 animate-rise" style={{ animationDelay: "60ms" }}>
            <div className="eyebrow mb-2 flex items-center gap-1.5">
              <IconSparkles className="h-3.5 w-3.5 text-accent" /> In one sentence
            </div>
            <p className="text-[17px] leading-relaxed text-text">“{oneLineSummary(inc)}”</p>
            <p className="mt-3 text-xs text-faint">Built only from computed numbers and recorded decisions, never from AI percentages.</p>
          </div>
          <NextStep inc={inc} />
        </div>

        <InjectionBanner injections={inc.injections} />

        <div className="grid gap-6 lg:grid-cols-[200px_minmax(0,1fr)]">
          <aside>
            <SectionNav />
          </aside>

          <div className="min-w-0 space-y-6">
            <Section
              id="observe"
              step={sec.observe.n}
              title="What users are seeing"
              subtitle="Observe · the honest error rate after exclusions, and how fast it burns the error budget"
              right={
                inc.budget && (
                  <div className="flex flex-wrap gap-x-5 gap-y-1 text-right">
                    <Stat label="Budget used" value={budgetPct(inc.budget.consumed_pct, { used: inc.budget.consumed })} />
                    <Stat label="Remaining" value={budgetPct(inc.budget.remaining_pct, { used: inc.budget.consumed, remaining: true })} />
                    <Stat label="Bad requests" value={inc.budget.consumed == null ? "—" : int(inc.budget.consumed)} />
                  </div>
                )
              }
            >
              {o ? (
                <div className="grid gap-8 xl:grid-cols-2">
                  <div>
                    <SubHead hint="Health checks and retries are removed so only real user requests count.">
                      Which requests count
                    </SubHead>
                    <ExclusionWaterfall observe={o} />
                    <ObserveExtras o={o} />
                  </div>
                  <div className="space-y-5">
                    <div>
                      <SubHead hint="1× spends the budget exactly on time; above the tier line, the alert fires.">
                        Burn rate ·{" "}
                        {o.is_burning ? <span className="text-bad">burning</span> : <span className="text-ok">not burning</span>} ·{" "}
                        <span className="font-mono normal-case">{burn(o.burn.long_burn_used)}</span>
                      </SubHead>
                      <BurnGauge burn={o.burn} />
                    </div>
                    <div>
                      <SubHead hint="A tier is only judged when we have enough data for its short window.">Alert tiers</SubHead>
                      <TierTable tiers={o.burn.tiers} dataWindow={o.burn.short_window} />
                    </div>
                  </div>
                </div>
              ) : (
                <Placeholder text="Pipeline has not computed the indicator yet." />
              )}
            </Section>

            <Section
              id="attribute"
              step={sec.attribute.n}
              title="What caused it"
              subtitle="Attribute · the exact config object, field and commit, with evidence you can open. The AI only reads."
            >
              <div className="grid gap-6 xl:grid-cols-[3fr_2fr]">
                <div>
                  <SubHead hint="Computed by rules from metrics, logs, spans and revisions.">Root cause</SubHead>
                  {inc.attribution ? <AttributionCard attribution={inc.attribution} /> : <Placeholder text="Attribution not run yet." />}
                </div>
                <div>
                  <SubHead hint="Advisory: it can add caution, never remove it.">AI reading</SubHead>
                  <AIReading ai={inc.ai} manualReview={inc.manual_review} />
                </div>
              </div>
            </Section>

            <Section
              id="decide"
              step={sec.decide.n}
              title="The fix and its safety checks"
              subtitle="Decide · Sardar proposes a fix ladder; code-enforced checks and a named human decide whether it runs"
            >
              <Decide inc={inc} onChanged={refresh} />
            </Section>

            <Section
              id="act"
              step={sec.act.n}
              title="Apply, verify, close"
              subtitle="Act · execute the approved fix (simulated), confirm recovery, then a human signs off"
            >
              <Act inc={inc} onChanged={refresh} />
            </Section>

            <Section
              id="history"
              step={sec.history.n}
              title="Everything that happened"
              subtitle="History · append-only record of what the machine proposed, what a human confirmed and what was refused"
            >
              <Timeline history={inc.history} />
            </Section>

            <Section
              id="trajectory"
              step={sec.trajectory.n}
              title="How the agent worked"
              subtitle="Trajectory · every step of the agent loop with its guardrail verdicts; replay it one step at a time"
            >
              <TrajectoryView incidentId={inc.id} />
            </Section>
          </div>
        </div>
      </div>
    </EvidenceDrawerProvider>
  );
}

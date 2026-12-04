"use client";

// Incident page (DESIGN.md §4.2). P1: header, one-line summary, 1 Observe, 2 Attribute.
// Sections 3–5 are placeholders until P3.
import Link from "next/link";
import { AIReading, InjectionBanner } from "./AIReading";
import AttributionCard from "./AttributionCard";
import BurnGauge from "./BurnGauge";
import { EvidenceDrawerProvider } from "./Evidence";
import ExclusionWaterfall from "./ExclusionWaterfall";
import TierTable from "./TierTable";
import { Section, SeverityBadge, SkeletonRows, Stat, StatusPill } from "../ui";
import { ApiError } from "@/lib/api";
import { getIncident } from "@/lib/data";
import { budgetPct, burn, dateTimeBst, hhmm, int, pct } from "@/lib/format";
import { oneLineSummary } from "@/lib/summary";
import type { IncidentDetail, ObserveResult } from "@/lib/types";
import { usePoll } from "@/lib/usePoll";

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
  return items.length ? <div className="flex flex-wrap gap-x-5 gap-y-1">{items}</div> : null;
}

function Header({ inc }: { inc: IncidentDetail }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
      <h1 className="font-mono text-lg font-semibold">{inc.id}</h1>
      <span className="text-muted">
        Scenario <span className="font-mono text-text">{inc.scenario_id}</span>
      </span>
      <SeverityBadge severity={inc.severity} />
      <StatusPill status={inc.status} />
      <span className="text-xs text-muted">
        autonomy <span className="font-mono text-text">{inc.autonomy_level}</span>
      </span>
      <span className="text-xs text-muted">
        reading <span className="font-mono text-text">{inc.reading}</span>
      </span>
      {inc.manual_review && (
        <span className="rounded border border-warn/60 px-1.5 py-0.5 text-xs text-warn">manual review</span>
      )}
      <span className="ml-auto text-xs text-muted">decision time {dateTimeBst(inc.decision_time)}</span>
    </div>
  );
}

function Placeholder({ text }: { text: string }) {
  return <p className="text-muted">{text}</p>;
}

export default function IncidentView({ id }: { id: string }) {
  const { data: inc, error, loading, updatedAt } = usePoll(`incident:${id}`, () => getIncident(id));

  if (loading && !inc) {
    return (
      <div className="space-y-4">
        <SkeletonRows rows={2} />
        <SkeletonRows rows={6} />
      </div>
    );
  }
  if (!inc) {
    const notFound = error instanceof ApiError && error.code === "NOT_FOUND";
    return (
      <div className="space-y-2">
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
  return (
    <EvidenceDrawerProvider incidentId={inc.id}>
      <div className="space-y-4">
        <Header inc={inc} />
        {error ? (
          <p className="text-xs text-warn">refresh failed · showing data from {updatedAt ? hhmm(updatedAt) : "earlier"}</p>
        ) : null}

        <p className="rounded-[8px] border border-border bg-surface-2 px-4 py-3 text-base leading-snug">
          “{oneLineSummary(inc)}”
        </p>

        <InjectionBanner injections={inc.injections} />

        <Section
          title="1 Observe"
          right={
            inc.budget && (
              <span className="text-xs text-muted">
                Budget used <span className="font-mono text-text">{budgetPct(inc.budget.consumed_pct, { used: inc.budget.consumed })}</span>
                {" · "}remaining <span className="font-mono text-text">{budgetPct(inc.budget.remaining_pct, { used: inc.budget.consumed, remaining: true })}</span>
                {" · "}
                <span className="font-mono">{int(inc.budget.consumed)}</span> bad requests
              </span>
            )
          }
        >
          {o ? (
            <div className="grid gap-6 lg:grid-cols-2">
              <div className="space-y-3">
                <h3 className="text-xs text-muted">Exclusions → user-visible</h3>
                <ExclusionWaterfall observe={o} />
                <ObserveExtras o={o} />
              </div>
              <div className="space-y-3">
                <h3 className="text-xs text-muted">
                  Burn · {o.is_burning ? <span className="text-bad">burning</span> : <span className="text-ok">not burning</span>}
                  {" "}· {burn(o.burn.long_burn_used)}
                </h3>
                <BurnGauge burn={o.burn} />
                <TierTable tiers={o.burn.tiers} dataWindow={o.burn.short_window} />
              </div>
            </div>
          ) : (
            <Placeholder text="Pipeline has not computed the indicator yet." />
          )}
        </Section>

        <Section title="2 Attribute">
          <div className="grid gap-6 lg:grid-cols-[3fr_2fr]">
            {inc.attribution ? (
              <AttributionCard attribution={inc.attribution} />
            ) : (
              <Placeholder text="Attribution not run yet." />
            )}
            <AIReading ai={inc.ai} manualReview={inc.manual_review} />
          </div>
        </Section>

        <Section title="3 Decide">
          <Placeholder text="Plan, safety chain and approvals: P3." />
        </Section>
        <Section title="4 Act + Verify">
          <Placeholder text="Execute, verify and close: P3." />
        </Section>
        <Section title="5 History">
          {inc.history.length ? (
            <ul className="space-y-0.5 font-mono text-xs">
              {inc.history.map((h, i) => (
                <li key={i}>
                  <span className="text-muted">{dateTimeBst(h.at)}</span> <span className="text-info">{h.actor}</span>{" "}
                  {h.event_type}
                  {h.note && <span className="text-muted"> · {h.note}</span>}
                </li>
              ))}
            </ul>
          ) : (
            <Placeholder text="No events yet." />
          )}
        </Section>
      </div>
    </EvidenceDrawerProvider>
  );
}

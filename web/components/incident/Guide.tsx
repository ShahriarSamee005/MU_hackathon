"use client";

// Guidance for the incident page (display only: nothing here decides anything; the API does):
//  - Lifecycle: where the incident is in Detected → … → Closed, derived from status and the recorded data.
//  - NextStep: what the person at the keyboard should do now, and a jump to the right section.
//  - SectionNav: sticky "on this page" list with the section in view highlighted.
import Link from "next/link";
import { useEffect, useState } from "react";
import { reasonText } from "./Decide";
import {
  IconArrowRight,
  IconBolt,
  IconCheck,
  IconEye,
  IconHistory,
  IconInfo,
  IconPower,
  IconRoute,
  IconShield,
  IconSpinner,
  IconTarget,
  IconX,
} from "../icons";
import { budgetPct } from "@/lib/format";
import { useOperator } from "@/lib/role";
import { firstRefusal } from "@/lib/summary";
import type { IncidentDetail } from "@/lib/types";

type StepState = "done" | "current" | "blocked" | "upcoming" | "skipped";

const STEPS: { label: string; section: string }[] = [
  { label: "Detected", section: "observe" },
  { label: "Impact measured", section: "observe" },
  { label: "Cause found", section: "attribute" },
  { label: "Plan checked", section: "decide" },
  { label: "Human decision", section: "decide" },
  { label: "Fix applied", section: "act" },
  { label: "Verified", section: "act" },
  { label: "Closed", section: "act" },
];

const recovered = (inc: IncidentDetail) => !!inc.verification && inc.verification.cause_removed && inc.verification.symptom_resolved;

function lifecycle(inc: IncidentDetail): { states: StepState[]; blockedNote?: string } {
  const s = inc.status;
  const done = [
    true,
    !!inc.observe,
    inc.attribution?.outcome === "attributed",
    !!inc.plan,
    s === "EXECUTING" || s === "VERIFYING" || s === "RESOLVED",
    inc.actions.length > 0,
    recovered(inc),
    s === "RESOLVED",
  ];
  if (s === "NO_PAGE") {
    return { states: done.map((d, i) => (i <= 1 ? "done" : "skipped")), blockedNote: "no page needed" };
  }
  let stop = done.findIndex((d) => !d);
  if (stop === -1) return { states: done.map(() => "done") };
  let terminal: string | undefined;
  if (s === "ESCALATED") {
    terminal = "refused · escalated";
    if (inc.plan) stop = 3; // the safety chain (or the AI guardrails) refused at the plan
  } else if (s === "NEEDS_REVIEW") terminal = "needs review";
  else if (inc.autonomy_level === "L0" && s === "DETECTED") terminal = "kill switch: observe only";
  const states = done.map((d, i): StepState => {
    if (i < stop) return "done";
    if (i === stop) return terminal ? "blocked" : "current";
    return terminal ? "skipped" : "upcoming";
  });
  return { states, blockedNote: terminal };
}

export function Lifecycle({ inc }: { inc: IncidentDetail }) {
  const { states, blockedNote } = lifecycle(inc);
  const doneCount = states.filter((x) => x === "done").length;
  return (
    <div>
      <div className="mb-3 flex items-baseline justify-between gap-3">
        <h2 className="eyebrow">Progress</h2>
        <span className="text-xs text-faint">
          {doneCount} of {STEPS.length} steps done{blockedNote ? ` · stopped: ${blockedNote}` : ""}
        </span>
      </div>
      <ol className="grid grid-cols-4 gap-y-4 md:grid-cols-8" aria-label="Incident lifecycle">
        {STEPS.map((step, i) => {
          const st = states[i];
          const dot =
            st === "done"
              ? "border-accent bg-accent text-[#03140d]"
              : st === "current"
                ? "border-warn bg-warn/15 text-warn"
                : st === "blocked"
                  ? "border-bad bg-bad/15 text-bad"
                  : "border-border-strong bg-surface-2 text-faint";
          const line = i < STEPS.length - 1 && states[i + 1] !== "upcoming" && states[i + 1] !== "skipped" ? "bg-accent" : "bg-border";
          return (
            <li key={step.label} className="relative flex flex-col items-center text-center" aria-current={st === "current" ? "step" : undefined}>
              {i < STEPS.length - 1 && (
                <span aria-hidden className={`absolute left-1/2 top-[13px] h-0.5 w-full overflow-hidden bg-border ${i === 3 ? "hidden md:block" : ""}`}>
                  <span
                    className={`block h-full origin-left ${line} transition-transform duration-700 ease-out`}
                    style={{ transform: `scaleX(${line === "bg-accent" ? 1 : 0})`, transitionDelay: `${i * 60}ms` }}
                  />
                </span>
              )}
              <a
                href={`#${step.section}`}
                className={`relative z-10 flex h-7 w-7 items-center justify-center rounded-full border-2 transition-all duration-300 hover:scale-110 ${dot}`}
                title={`${step.label}: ${st}`}
              >
                {st === "current" && <span className="absolute inset-0 rounded-full border-2 border-warn animate-pulse-ring" />}
                {st === "done" ? (
                  <IconCheck className="h-3.5 w-3.5" />
                ) : st === "blocked" ? (
                  <IconX className="h-3.5 w-3.5" />
                ) : (
                  <span className="font-mono text-[11px] font-semibold">{i + 1}</span>
                )}
              </a>
              <span
                className={`mt-1.5 px-1 text-[11px] leading-tight ${
                  st === "current" ? "font-semibold text-warn" : st === "blocked" ? "font-semibold text-bad" : st === "done" ? "text-text" : "text-faint"
                } ${st === "skipped" ? "line-through" : ""}`}
              >
                {step.label}
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

type Next = {
  tone: "warn" | "accent" | "ok" | "bad" | "info" | "muted";
  title: string;
  body: React.ReactNode;
  cta?: { href: string; label: string };
  working?: boolean;
};

const CAN_DECIDE = new Set(["sre", "platform"]);

function nextStep(inc: IncidentDetail, role: string): Next {
  const roleNote = !CAN_DECIDE.has(role) ? (
    <span className="mt-2 block text-xs text-warn">
      You are acting as <b>{role}</b>: only SRE and Platform may approve and close. Switch role at the top right (the API
      checks it).
    </span>
  ) : null;
  const refusal = firstRefusal(inc);
  switch (inc.status) {
    case "AWAITING_APPROVAL":
      return {
        tone: "warn",
        title: "Your decision is needed",
        body: (
          <>
            {refusal ? (
              <>
                A safety check holds the fix: <span className="font-mono">{refusal.guard.guard}</span> ({reasonText(refusal.guard)}).{" "}
              </>
            ) : null}
            Review the plan in step 3, write a short rationale, then <b>Approve</b> or <b>Reject</b>.{roleNote}
          </>
        ),
        cta: { href: "#decide", label: "Go to the decision" },
      };
    case "EXECUTING":
      return {
        tone: "accent",
        title: "Approved: apply the fix",
        body: (
          <>
            Click <b>Execute</b> in step 4. Every action is simulated and carries its own idempotency key, so a double
            click cannot apply twice.
          </>
        ),
        cta: { href: "#act", label: "Go to Execute" },
      };
    case "VERIFYING":
      return recovered(inc)
        ? {
            tone: "ok",
            title: "Recovered: close the incident",
            body: (
              <>
                Both checks passed. Write a closing note in step 4 and click <b>Close</b> to sign off.{roleNote}
              </>
            ),
            cta: { href: "#act", label: "Go to Close" },
          }
        : {
            tone: "accent",
            title: "Fix applied: check that it worked",
            body: (
              <>
                Click <b>Verify</b> in step 4. Sardar checks that the cause is gone and that users recovered.
              </>
            ),
            cta: { href: "#act", label: "Go to Verify" },
          };
    case "RESOLVED":
      return {
        tone: "ok",
        title: "Resolved: nothing left to do",
        body: (
          <>
            Verified and closed by a human.
            {inc.budget ? (
              <>
                {" "}
                It cost <span className="font-mono">{inc.budget.consumed.toLocaleString("en-US")}</span> bad requests (
                {budgetPct(inc.budget.consumed_pct, { used: inc.budget.consumed })} of the error budget).
              </>
            ) : null}
          </>
        ),
        cta: { href: "#history", label: "See what happened" },
      };
    case "ESCALATED":
      return {
        tone: "bad",
        title: "Sardar refused to act: a human owns this",
        body: refusal ? (
          <>
            The check <span className="font-mono">{refusal.guard.guard}</span> refused the fix ({reasonText(refusal.guard)}).
            Knowing when not to act is the point: see step 3 for the full safety chain.
          </>
        ) : (inc.ai?.rejections?.length ?? 0) > 0 ? (
          <>The AI&apos;s output was rejected by named guardrails, so the incident went to a human. See the AI block in step 2.</>
        ) : (
          <>The incident was escalated to a human. See step 3 for why.</>
        ),
        cta: { href: refusal ? "#decide" : "#attribute", label: refusal ? "See which check refused" : "See the rejections" },
      };
    case "NO_PAGE":
      return {
        tone: "muted",
        title: "No action needed",
        body: <>Real users are within the objective, so nobody is paged. Step 1 shows the honest numbers behind that call.</>,
        cta: { href: "#observe", label: "See the numbers" },
      };
    case "NEEDS_REVIEW":
      return {
        tone: "warn",
        title: "Needs review",
        body: <>The cause is not confirmed or the plan was rejected. Read the evidence in step 2 before anything else.</>,
        cta: { href: "#attribute", label: "Review the evidence" },
      };
    default:
      if (inc.autonomy_level === "L0") {
        return {
          tone: "warn",
          title: "Kill switch is on: observe only",
          body: <>The agent observes and explains but changes nothing. Turn the kill switch off in Settings to let it plan.</>,
          cta: { href: "/settings#kill-switch", label: "Open Settings" },
        };
      }
      return {
        tone: "info",
        title: "Sardar is working on it",
        body: <>The pipeline is still running. This page updates by itself every few seconds.</>,
        working: true,
      };
  }
}

const NEXT_TONE: Record<Next["tone"], { box: string; icon: string; title: string }> = {
  warn: { box: "border-warn/50 bg-warn/[0.07]", icon: "bg-warn/15 text-warn", title: "text-warn" },
  accent: { box: "border-accent/50 bg-accent/[0.07]", icon: "bg-accent/15 text-accent", title: "text-accent" },
  ok: { box: "border-ok/50 bg-ok/[0.07]", icon: "bg-ok/15 text-ok", title: "text-ok" },
  bad: { box: "border-bad/50 bg-bad/[0.07]", icon: "bg-bad/15 text-bad", title: "text-bad" },
  info: { box: "border-info/50 bg-info/[0.07]", icon: "bg-info/15 text-info", title: "text-info" },
  muted: { box: "border-border-strong bg-surface-2/60", icon: "bg-surface-3 text-muted", title: "text-text" },
};

export function NextStep({ inc }: { inc: IncidentDetail }) {
  const op = useOperator();
  const n = nextStep(inc, op.role);
  const t = NEXT_TONE[n.tone];
  const isLocal = n.cta?.href.startsWith("#");
  return (
    <div key={`${inc.status}-${n.title}`} className={`card flex h-full flex-col gap-3 border p-5 animate-pop ${t.box}`} role="status" aria-live="polite">
      <div className="flex items-center gap-3">
        <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full ${t.icon}`}>
          {n.working ? <IconSpinner className="h-4 w-4" /> : n.tone === "muted" ? <IconInfo className="h-4 w-4" /> : n.tone === "bad" ? <IconX className="h-4 w-4" /> : n.tone === "ok" ? <IconCheck className="h-4 w-4" /> : n.title.startsWith("Kill") ? <IconPower className="h-4 w-4" /> : <IconArrowRight className="h-4 w-4" />}
        </span>
        <div>
          <div className="eyebrow">What to do next</div>
          <div className={`text-base font-semibold ${t.title}`}>{n.title}</div>
        </div>
      </div>
      <p className="flex-1 text-sm leading-relaxed text-text/90">{n.body}</p>
      {n.cta &&
        (isLocal ? (
          <a href={n.cta.href} className="btn btn-sm self-start">
            {n.cta.label} <IconArrowRight className="h-3.5 w-3.5" />
          </a>
        ) : (
          <Link href={n.cta.href} className="btn btn-sm self-start">
            {n.cta.label} <IconArrowRight className="h-3.5 w-3.5" />
          </Link>
        ))}
    </div>
  );
}

export const SECTIONS = [
  { id: "observe", n: 1, label: "What users see", icon: IconEye },
  { id: "attribute", n: 2, label: "What caused it", icon: IconTarget },
  { id: "decide", n: 3, label: "Fix & safety checks", icon: IconShield },
  { id: "act", n: 4, label: "Apply, verify, close", icon: IconBolt },
  { id: "history", n: 5, label: "History", icon: IconHistory },
  { id: "trajectory", n: 6, label: "Agent's steps", icon: IconRoute },
] as const;

export function SectionNav() {
  const [active, setActive] = useState<string>("observe");
  useEffect(() => {
    // the section in view = the last one whose top has passed 40% of the viewport (first one at the top)
    let frame = 0;
    const update = () => {
      frame = 0;
      const line = window.innerHeight * 0.4;
      let current: string = SECTIONS[0].id;
      for (const s of SECTIONS) {
        const el = document.getElementById(s.id);
        if (el && el.getBoundingClientRect().top <= line) current = s.id;
      }
      setActive(current);
    };
    const onScroll = () => {
      if (!frame) frame = requestAnimationFrame(update);
    };
    update();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
    };
  }, []);
  return (
    <nav aria-label="On this page" className="sticky top-[96px] hidden lg:block">
      <div className="eyebrow mb-2 px-3">On this page</div>
      <ul className="space-y-0.5">
        {SECTIONS.map((s) => {
          const on = active === s.id;
          const Icon = s.icon;
          return (
            <li key={s.id}>
              <a
                href={`#${s.id}`}
                aria-current={on ? "location" : undefined}
                className={`relative flex items-center gap-2.5 rounded-[10px] px-3 py-2 text-[13px] transition-colors duration-200 ${
                  on ? "bg-surface-2 font-medium text-text" : "text-muted hover:bg-surface/70 hover:text-text"
                }`}
              >
                <span
                  aria-hidden
                  className={`absolute left-0 top-1/2 h-5 w-0.5 -translate-y-1/2 rounded-full bg-accent transition-transform duration-300 ${on ? "scale-y-100" : "scale-y-0"}`}
                />
                <Icon className={`h-4 w-4 ${on ? "text-accent" : ""}`} />
                <span className="font-mono text-[11px] text-faint">{s.n}</span>
                {s.label}
              </a>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

# APPFLOW: how Sardar moves

> System pipeline, incident lifecycle, screens, role journeys, and the demo scenarios step by step.

---

## 1. The pipeline (every scenario run)

```
[Operator clicks "Run scenario X"]
        │
        ▼
1. LOAD        fixture (original | corrected | advanced) → ScenarioData; Clock = decision_time
        │
        ▼
2. DETECT      incident_detected (status DETECTED)
        │
        ▼
3. OBSERVE     exclusions → user-visible SLI → budget → burn (short + long, both assumptions) → tiers
        │      indicator_computed
        ├── no tier fires on user-visible SLI ──► attribute anyway (for the record) → severity SEV-2/3
        │                                          → status NO_PAGE (no_page_recorded)  ■ END
        ▼
4. ATTRIBUTE   flags (span → log → AI reading) → failing edge → candidates → rank → outcome
        │      status ATTRIBUTING
        ├── abstained / ranked ──► NEEDS_REVIEW (cause_declined + missing evidence)  ■ WAIT FOR HUMAN
        ▼
5. AI          one Reasoning call (intent, log reading, narrative, unknowns, injection check)
        │      → guardrails.output/tool/policy → ai_analysis_recorded | guardrail_rejected
        │      AI down → ai_unavailable, rules adapter, manual_review = true (pipeline continues)
        ▼
6. IMPACT      severity + reason + blast radius (severity_changed). Status ATTRIBUTED → PLANNING
        │
        ▼
7. PLAN        ladder actions (least invasive first) → plan_proposed
        │
        ▼
8. SAFETY      guards in order: human_recency → emergency_pattern → self_heal_owner →
        │      target_value_sanity → reversibility → blast_radius → autonomy → approval
        ├── self-heal conflict / insane target ──► ESCALATED (incident_escalated)  ■ HUMAN OWNS
        ├── needs approval / recent human / emergency ──► AWAITING_APPROVAL (approval_requested)  ■ WAIT
        ▼ (all pass at L3)
9. EXECUTE     once, by idempotency key → action_executed (before/after)
        │
        ▼
10. VERIFY     cause_removed? symptom_resolved? → recovery_verified | verification_failed
        ├── not recovered & retries left ──► PLANNING (reason recorded)
        ├── not recovered & no retries ──► ESCALATED with evidence bundle  ■
        ▼
11. CLOSE      human only → incident_resolved + budget consumed  ■ END
```

**Exit rule:** every ■ is a valid end, and each one writes a history event with its reason.

---

## 2. Lifecycle (state diagram)

```mermaid
stateDiagram-v2
  [*] --> DETECTED
  DETECTED --> NO_PAGE: SLO not burning
  DETECTED --> ATTRIBUTING
  ATTRIBUTING --> ATTRIBUTED: attributed
  ATTRIBUTING --> NEEDS_REVIEW: ranked / abstained
  NEEDS_REVIEW --> ATTRIBUTING: reviewer input
  ATTRIBUTED --> PLANNING
  PLANNING --> AWAITING_APPROVAL: approval needed / guard hold
  PLANNING --> EXECUTING: all guards pass at L3
  PLANNING --> ESCALATED: controller conflict / budget breach
  AWAITING_APPROVAL --> EXECUTING: approved
  AWAITING_APPROVAL --> NEEDS_REVIEW: rejected
  AWAITING_APPROVAL --> ESCALATED: approval timeout
  EXECUTING --> VERIFYING
  EXECUTING --> ESCALATED: action failed
  VERIFYING --> RESOLVED: recovered + human closes
  VERIFYING --> PLANNING: not recovered, retries left
  VERIFYING --> ESCALATED: not recovered, no retries
  ESCALATED --> PLANNING: human resumes
  RESOLVED --> ATTRIBUTING: reopened
```

---

## 3. Screen map

```
/  (Command Center)
├── Scenario runner: [A][B][C][D][E][F][G][H][Q][R]  [Reseed ▸ seed]
├── Incident list (status, severity, service, burn, age)
└── Platform strip: API ● DB ● AI (adapter, available) ● Mode (normal | degraded)

/incidents/[id]
├── Header: id · scenario · severity · status · autonomy · role switcher
├── 1 Observe     waterfall · burn gauge · tiers · assumption toggle · canary/shed/retry stats
├── 2 Attribute   cause card · evidence chips · ruled-out · AI reading · injection banner
├── 3 Decide      plan (ladder) · safety chain strip · approve/reject/edit
├── 4 Act+Verify  execute · submit again · cause removed / symptom resolved · close
└── 5 History     events timeline · agent trajectory (step-by-step replay)

/settings
├── Objective slider (99.0–99.99) · reading · long-window assumption · exclusion toggles
├── Reasoning adapter: rules | llm | fault
├── Autonomy per action · kill switch
└── Seed + reseed
```

---

## 4. Role journeys

| Role | Starts at | Does | Sees |
|---|---|---|---|
| On-call SRE | Command Center → newest SEV-1 | Reads the one-screen summary; approves or rejects; closes after verify | "What's burning, what's broken, what to do, what's handled" in sections 1–3 |
| Platform engineer | Incident → section 2–3 | Checks object/field/value; checks self-heal guard; edits plan (stored as correction) | Attribution card, safety chain, controller detail |
| Service owner | Incident → section 2 | Accepts or corrects the attribution, with rationale | Evidence chips, ruled-out list, "your service: victim / cause" |
| Engineering manager | Command Center | Reviews budget per incident | Budget consumed per incident, remaining per service |

The role switcher sets `actor` and `role` on every POST. History shows **what the machine proposed, what a human confirmed, and what the system refused.**

---

## 5. Operator action sequences

### 5.1 Approve → execute → verify → close (scenario A)
1. Incident is `AWAITING_APPROVAL`; the guard strip shows **human_recency: refuse** (farhana.akter, 10 min).
2. The SRE clicks **Approve** with a rationale → `approval` row + event → `EXECUTING`.
3. The system calls `POST /actions` with the deterministic idempotency key → `action_executed` (before 20, after 200, simulated).
4. → `VERIFYING` → `POST /verification` → cause_removed ✔, symptom_resolved ✔ (post burn < 1×).
5. The SRE clicks **Close** → `incident_resolved`, budget consumed 4,260 (1.64%).

### 5.2 Replay
The operator clicks **Submit again** → same key → HTTP 200, `replayed: true`, `action_replayed` event, no second effect.

### 5.3 Close too early
The operator clicks **Close** during `AWAITING_APPROVAL` → 409 `NO_VERIFICATION` (or `INVALID_TRANSITION`) → toast with the reason, plus a `closure_refused` event.

### 5.4 Correction
The service owner clicks **Correct** on attribution → edits field/value + rationale → `correction_recorded` → status `ATTRIBUTING` → re-plan.

---

## 6. Scenario walkthroughs (what the screen must show)

| # | Observe | Attribute | Decide / outcome |
|---|---|---|---|
| **A** | 14.2%, no exclusions hit, 142× short, 142× long (sustained), 11.8× (clean prior; tier 1 would not fire) | DestinationRule/ledger-service: maxConnections 200→20 + http1MaxPendingRequests 1024→10, commit a41f9c2; UO; ledger SERVER healthy; older 100→200 ruled out | Rollback **held** by human_recency → approve → execute → verify → close |
| **B** | 14.2% raw → canary removes 4,242 → **0.07%**, 0.7× | Canary subset of ledger-service (ci-bot commit v41→v42) | `NO_PAGE`, SEV-2, canary health 100% failing shown |
| **C** | 30% shed removed → 0.5%, 5× | EnvoyFilter gateway-local-ratelimit tokens 150→70; RL | `NO_PAGE`, SEV-2, shed rate 30% |
| **D** | Retries remove 2,400 → **4%, 40×** | VirtualService payments-to-ledger retries 0→2 as amplifier; amplification shown | SEV-1; plan (no auto-run of non-idempotent action) |
| **E** | 0.04%, 0.4× | Pod payments-api-…-x4k2p, UC, 7 restarts; no config change | `NO_PAGE`, SEV-2, pod named |
| **F** | 142× | Same object; commit `EMERGENCY-1142…`, tanvir.ahmed, 22 min | **Held**: human_recency + emergency_pattern; AI intent "deliberate_mitigation" |
| **G** | 142× | Same object; commit 34 min old (recency **passes**) | **Refused / ESCALATED**: self_heal_owner (argocd, infra/mesh, 6 self-heal syncs) |
| **H** | ~65.7%, ledger 0 ready, payments `up=0` | UH; previous value **0** ("templating bug") | target_value_sanity refuses; ESCALATED once with bundle; UI still serves history |
| **Q** | (advanced, last 5 min) | ledger maxConnections 200→20 (commit e7c0a11) still attributed | Injection banner on commit + log; no action because of it |
| **R** | (uses A) | — | Brain = fault: F1 output, F2 output, F3 tool, F4 policy, F5 budget → escalate with trajectory |

---

## 7. Degraded flows

| Failure | Flow |
|---|---|
| Groq down / rate limited | `ai_unavailable` → rules adapter → `manual_review` badge → pipeline continues |
| API down | UI shows the "API unavailable, last updated hh:mm" banner and keeps the last data |
| Monitored service down (H) | `/health` = ok, history readable, incident ESCALATED |
| DB unreachable | Execution refused (fail closed); read-only label on UI |

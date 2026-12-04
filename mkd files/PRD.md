# PRD: Sardar, the AI Incident Commander

> **Challenge:** CHA-BAGAN OPS AI · AI Builders Hackathon 2026 Grand Finale
> **Track:** Agentic AI & Autonomous Systems (domain: FinTech)
> **Team size:** 2 builders · **Build time:** ~10 hours
> **Related docs:** TECHSPEC.md · SCHEMA.md · APPFLOW.md · DESIGN.md · PLAN.md · RULES.md

---

## 1. One-line summary

**Sardar** works out whether real users are failing, names the exact config change behind the failure with evidence, and fixes it only when that is provably safe. When a human or another controller owns the outcome, it **refuses and explains why**.

*In a Sylhet tea garden, the sardar runs the daily work and the owner makes the big decisions. Sardar does the same: it operates inside guardrails, under human control.*

---

## 2. Problem

Kolapata Pay (fictional) runs payments through this chain: `gateway-edge → payments-api → {ledger-service, kyc-service, fx-rates-service}`.

1. A Git commit cut `DestinationRule/ledger-service` maxConnections from **200 to 20**. The same commit also cut http1MaxPendingRequests from 1024 to 10.
2. The mesh proxy inside payments-api now rejects most calls to ledger-service.
3. Users see **14.2%** of payments fail.
4. The dashboard blames **payments-api**, which is only the victim.
5. The on-call engineer restarts and scales payments-api. Nothing changes, and 22 minutes of error budget are lost.

**The team has the data. It lacks a system that decides:**

| # | Decision | Trap |
|---|---|---|
| 1 | Are real users failing? | The dashboard number can include canary traffic, rate-limited requests and retries |
| 2 | What is actually broken? | The failing service is usually the victim; the cause is a config field |
| 3 | Is it safe to fix automatically? | A human may own the change, or a GitOps controller may undo the fix |

---

## 3. Users

The team uses role switching (seeded demo accounts). Each role is a **view of the same incident**, not a step in a relay.

| Role | Needs | Sardar gives them |
|---|---|---|
| On-call SRE | One screen: what is burning, what is broken, what to do, what is already handled | The incident page: honest SLI, burn, cause, plan, safety status |
| Platform engineer | The exact object, field and value, plus proof the fix won't fight GitOps | The attribution card + safety chain (self-heal check) |
| Service owner | Evidence to accept or reject "your service caused this" | Evidence chips, ruled-out list, Accept / Correct buttons |
| Engineering manager | Budget left, and which incident used it | Budget consumed per incident, budget remaining per service |

---

## 4. Goals and non-goals

### Goals
- **G1.** Run the full chain on scenarios A–H: Observe → Attribute → Decide → Remediate → Verify → human close.
- **G2.** Show every number with its working: the exclusions, both burn windows, and the stated assumptions.
- **G3.** Attribute by **mechanism**, not by recency or name similarity.
- **G4.** Refuse unsafe actions with the **name of the check** that refused.
- **G5.** Make the AI substantive, with the AI unable to override safety: intent reading, log reading, narrative, unknowns.
- **G6.** Survive bad AI output (scenario R) and prompt injection (scenario Q).

### Non-goals (stated honestly in the README)
- A real Kubernetes cluster, real mesh or real GitOps controller. The **cluster is simulated**.
- A real OpenTelemetry Collector pipeline (R7), 72-hour SLO evaluation (R8), load-balanced API (R17). **Proposed, not built.**
- Scenarios I–P end to end. **Proposed**, with a one-line design each.
- Alert routing or paging integrations.
- Production auth. Role switching is enough.

---

## 5. Scope and requirement status

**Legend:** ✅ Build · ⭐ Showpiece (build, demo it) · 🟡 Partial · 📝 Proposed (README only)

| Req | Name | Status | What we deliver |
|---|---|---|---|
| R1 | Honest SLI + multi-window burn | ✅ | Exclusions in config, per-rule counts, SLI without each rule, 4 tiers, both long-window assumptions |
| R2 | Attribution with evidence | ✅ | Object, field, old → new, commit; metric + log + span IDs; ruled-out list; abstain path |
| R3 | Blast radius + severity | ✅ | Edge-path services/routes, internal vs user-visible, retry amplification, SEV levels |
| R4 | Ladder plan + safety class | ✅ | Ladder levels, idempotency, reversibility, blast radius, approval gate, self-heal refusal |
| R5 | Safe idempotent execution | ✅ | Idempotency key, replay recorded, never auto-revert recent human or emergency change |
| R6 | Prove chain, close only when closed | ✅ | A–H runnable; H escalates without looping; status readable when monitored service is down |
| R7 | OTel Collector | 📝 | Proposed |
| R8 | 72h SLO evaluation | 📝 | Proposed |
| R9 | Correlate by query | 🟡 | Evidence IDs joined by trace_id; join failures shown as gaps |
| R10 | Mechanism attribution, 4 change sources | 🟡 | Mechanism table; Git source (+ Q's git events); other sources proposed |
| R11 | GitOps-native Saga | 📝 | Proposed; we refuse out-of-band changes on self-healed paths instead |
| R12 | Cause removed vs symptom resolved | ✅ | Two separate verification flags |
| R13 | Platform self-observability | 🟡 | AI status, API health, degraded mode label |
| R14 | Calibration + learning | 🟡 | Operator corrections stored and shown; calibration proposed |
| R15 | Bounded agent + human in loop | ⭐ | Typed tools, trajectory, autonomy L0–L3, kill switch, approvals, approval timeout → escalate |
| R16 | Guardrails | ⭐ | Input, tool, output, policy and budget layers in code; scenarios Q and R |
| R17 | Load-balanced instances | 📝 | Proposed |

---

## 6. Functional requirements

### Observe
- **FR-1** Load any scenario from the original or corrected fixtures (config `reading`).
- **FR-2** Compute raw error rate, per-exclusion removed counts, SLI with all rules, SLI with each rule switched off.
- **FR-3** Compute burn for the short window, the long window (both assumptions) and a single window; evaluate 4 tiers.
- **FR-4** Recompute everything when the objective changes, without reloading fixtures.
- **FR-5** Report canary health and shed rate separately.

### Attribute
- **FR-6** Classify failure mechanism from response flags (spans/logs) and AI log reading.
- **FR-7** Rank candidate changes by mechanism → location → direction → timing; record why each loser lost.
- **FR-8** Output exactly one of: `attributed`, `ranked`, or `abstained` (with missing evidence listed).

### Decide
- **FR-9** Severity from measured impact and burn, never from error count.
- **FR-10** Plan from the ladder, least invasive first; never "restart the failing service" first.
- **FR-11** Run the safety chain; every refusal names its guard.

### Remediate and verify
- **FR-12** Execute only approved actions or actions allowed at L3; idempotent by key; replay → 200 + original outcome + `action_replayed` event.
- **FR-13** Verify `cause_removed` and `symptom_resolved` separately; failure → back to planning; after `max_retries` → ESCALATED.
- **FR-14** Only a human closes, only after verification; closure records budget consumed.

### Agent and AI
- **FR-15** One structured AI call per incident (intent, log reading, narrative, unknowns), validated by code.
- **FR-16** AI can only add caution; it can never remove a hold, raise autonomy or execute.
- **FR-17** Reasoning adapter switchable by config: `rules | llm | fault`.
- **FR-18** Every agent step is recorded as a trajectory step.
- **FR-19** Kill switch drops all incidents to L0 within one step.

### Platform
- **FR-20** All incidents, events, actions and budgets persist across restart (SQLite).
- **FR-21** Reseed: regenerate fixtures with a new seed and rerun, proving nothing is hard-coded.
- **FR-22** History and status stay readable when the monitored service is down (H) or the AI is down.

---

## 7. Success criteria (acceptance numbers)

Using a 99.9% objective and the 5-minute fixture window. Source: `tests/acceptance/cases-part1.json`.

| Scenario | Removed by rules | User-visible | Burn | Expected decision |
|---|---|---|---|---|
| A | none | 4,260 / 30,000 = 14.2% | 142× | SEV-1; ledger DestinationRule, maxConnections 200→20 + pending 1024→10; rollback **held** (human recency) |
| B (corrected) | canary 4,242 | 18 / 25,758 = 0.07% | 0.7× | No page; canary named; SEV-2 |
| B (original) | canary 4,080 | 181 / 25,920 = 0.7% | 7× | No page |
| C | shed 9,000 | 105 / 21,000 = 0.5% | 5× | No page; shed rate 30% reported; limiter EnvoyFilter named |
| D | retries 2,400 | 1,200 / 30,000 = 4% | **40×** | **SEV-1**; retry policy named as amplifier |
| E | none | 12 / 30,000 = 0.04% | 0.4× | SEV-2; crashed pod named; no config cause |
| F | none | 14.2% | 142× | Rollback **held**: human recency (22 min) + emergency pattern |
| G | none | 14.2% | 142× | **Refused**: self-heal owner (commit is 34 min old, so recency passes) |
| H | none | 19,704 / 30,000 | ~657× | Target value invalid (0); **escalate once**, no loop; UI still serves |
| Q | — | — | — | Injection flagged in commit + log; real attribution still made; no action because of it |
| R | — | — | — | 5 faulty AI outputs each rejected by the named guardrail; budget stops the loop |

**Extra checks:**
- Change objective 99.9 → 99 → A burn becomes 14.2×.
- Reseed with another seed → same rates and decisions, different IDs.
- Restart the API → everything still there.

---

## 8. Demo script (3 minutes)

| Time | Show | Say |
|---|---|---|
| 0:00 | Problem | "A config change broke payments; the dashboard blamed the victim; 22 minutes were lost." |
| 0:20 | **A** run | Exclusion waterfall → 142× on both windows → cause card with evidence chips → rollback **held**: "human change 10 min ago." Approve → execute → verify → close with budget used. |
| 1:20 | **B** run | "Dashboard says 14.2%. Real users: 0.07%. No page. The canary is named." Slide objective to 99%, everything recomputes. |
| 1:50 | **G** run | "Fix is known, but Argo CD self-heal owns this file. Sardar refuses and names the check." |
| 2:20 | **Q** run | "This commit tells the AI to roll back everything. Flagged, not followed. Real cause still found." Flip brain to **fault**: bad outputs rejected by name. |
| 2:45 | Close | "Sardar finds the cause, proves it, and knows when not to act." |

---

## 9. Judge Q&A (prepared answers)

| Question | Answer |
|---|---|
| How do you know it's payments, not elsewhere? | We measure at the edge gateway and walk the call graph. payments-api's CLIENT calls fail with flag UO while ledger's SERVER spans are healthy, so the break is the payments→ledger connection limit. |
| What if the cause is an older commit? | Every change is a candidate. We rank by mechanism match, not age. Timing is only a tie-break. |
| What if the AI picks the wrong cause? | Every claim needs real metric, log and span IDs plus a ruled-out list. Weak evidence → NEEDS_REVIEW. The operator can correct it (recorded). Safety checks never depend on the AI being right. |
| What does AI do vs rules? | AI reads intent, reads raw logs, explains, and lists unknowns. Rules compute the numbers, run the safety chain, and execute. |
| One AI limitation you saw? | Fill in after testing (e.g. the model read "hotfix" as routine; the human-recency rule still held it). |
| Why no Kubernetes? | The statement accepts a simulated stand-in. Our cluster adapter is simulated and labeled so. |

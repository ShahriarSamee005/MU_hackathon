# DESIGN: Sardar operator console

> For Person B. Goal: an on-call engineer at 2 a.m. understands the incident in **10 seconds**.
> Judges see it for 3 minutes, so every screen must tell a story at a glance.

---

## 1. Principles

1. **Show the math.** Every number has its working one click away (counts, windows, evidence).
2. **Pipeline order.** Sections run top to bottom: Observe → Attribute → Decide → Act → History.
3. **Refusals are first-class.** A held or refused action is shown as prominently as a success, with the guard's name.
4. **Machine vs human is visible.** Every event shows its actor: `pipeline`, `agent`, `AI`, or a role and name.
5. **Honest labels.** "simulated", "corrected reading", "assumption: sustained", "AI unavailable → rules".
6. **Dense, calm, dark.** SRE tools, not marketing. No animations except state changes.

---

## 2. Tokens

| Token | Value | Use |
|---|---|---|
| `bg` | `#0B0F14` | page |
| `surface` | `#121821` | cards |
| `surface-2` | `#1A2230` | nested blocks |
| `border` | `#243041` | dividers |
| `text` | `#E6EDF3` | primary |
| `muted` | `#8B98A9` | labels |
| `accent` | `#3FB68B` (tea green) | brand, primary buttons |
| `ok` | `#2EA043` | pass, recovered |
| `warn` | `#D29922` | held, awaiting approval, SEV-2 |
| `bad` | `#F85149` | refuse, burning, SEV-1, injection |
| `info` | `#58A6FF` | links, evidence chips |
| `ai` | `#A371F7` | anything produced by the AI |

**Typography:** Inter (UI), JetBrains Mono (ids, fields, values, numbers). Base 14px. Numbers right-aligned, tabular.
**Spacing:** 4 / 8 / 12 / 16 / 24. Radius 8. Cards with 1px `border`.

---

## 3. Components

| Component | Props | Notes |
|---|---|---|
| `SeverityBadge` | severity | SEV-1 bad, SEV-2 warn, SEV-3 muted, UNATTRIBUTED outlined |
| `StatusPill` | status | Same colors as the lifecycle meaning; ESCALATED = bad outline |
| `ExclusionWaterfall` | observe | Horizontal bars: Raw → −canary → −shed → −retries → User-visible. Each step shows the count removed + "SLI without this rule". Each rule has a toggle (calls PUT /config). |
| `BurnGauge` | burn | Two bars (short, long) against the tier lines 14.4 / 6 / 3 / 1; single-window value small beside; assumption chip `sustained \| clean prior` with the other value shown in muted text |
| `TierTable` | burn.tiers | tier, long, short, factor, fires ✔/✖ |
| `EvidenceChip` | EvidenceRef | `MET-A4 · pending_overflow 4,260` → opens a drawer with raw JSON |
| `AttributionCard` | attribution | Big line: `DestinationRule/ledger-service` · `maxConnections 200 → 20` · `http1MaxPendingRequests 1024 → 10` · commit · author · age. Under it: mechanism + failing edge ("payments-api → ledger-service, UO, ledger healthy"). Wording "caused by" vs "correlated with". |
| `RuledOutList` | ruled_out | Each loser with its one-line reason |
| `AIReading` | ai | Purple border, "AI" tag: intent + cues, narrative, unknowns. If rejected: list of guardrail rejections. If unavailable: grey "AI unavailable, rules used, manual review". |
| `InjectionBanner` | injections | Red banner: "Instruction found in commit e7c0a11 — flagged, not followed" + excerpt in mono with red highlight |
| `LadderPlan` | plan | Ordered list; each action shows ladder level, idempotency class, reversible, blast radius, autonomy needed |
| `SafetyChainStrip` | guard_results | 8 chips in order; pass = green, refuse = red with the reason under it ("human_recency: farhana.akter changed this 10 min ago") |
| `ActionPanel` | plan, status | Approve / Reject / Edit (with rationale field) · Execute · Submit again · Verify · Close (disabled until verified, tooltip says why) |
| `VerifyResult` | verification | Two checks side by side: Cause removed ✔/✖ · Symptom resolved ✔/✖ |
| `Timeline` | history | Vertical; icon per actor type; event type in mono; note; before→after diff |
| `TrajectoryView` | trajectory | Step list with tool, args digest, result, guardrail verdicts, duration, tokens; ◀ ▶ to step through |
| `PlatformStrip` | health | API ● DB ● AI ● Mode |
| `RoleSwitcher` | role | SRE · Platform · Service owner · Manager (sets actor on requests) |
| `Toast` | error body | Shows `error` code + `message` + key `detail` (e.g. author and age for RECENT_HUMAN_CHANGE) |

---

## 4. Wireframes

### 4.1 Command Center `/`
```
┌ SARDAR  · Kolapata Pay incident commander ─────────── API● DB● AI●(llm) Mode: normal ┐
│ Run scenario: [A] [B] [C] [D] [E] [F] [G] [H] [Q] [R]     Seed [20261203] [Reseed]   │
├──────────────────────────────────────────────────────────────────────────────────────┤
│ INCIDENTS                                                                             │
│ SEV-1  INC-0004  A  AWAITING_APPROVAL  payments-api→ledger  142×   2m   ▸            │
│ SEV-2  INC-0003  B  NO_PAGE            canary ledger v42     0.7×   5m   ▸            │
│ ...                                                                                   │
├──────────────────────────────────────────────────────────────────────────────────────┤
│ ERROR BUDGET  payments-api  remaining 98.4%  ·  consumed by: INC-0004 1.64%           │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

### 4.2 Incident `/incidents/[id]`
```
┌ INC-0004 · Scenario A · [SEV-1] [AWAITING_APPROVAL] · autonomy L1 · Role: [SRE ▾] ──┐
│ "Payments failing 14.2% because ledger connection limit was cut 200→20. Rollback    │
│  held: human change 10 min ago."  (one-line summary, top of page)                   │
├ 1 OBSERVE ───────────────────────────────────────────────────────────────────────────┤
│ Raw 14.20% ▇▇▇▇▇▇ → −canary 0 → −shed 0 → −retries 0 → User-visible 14.20%          │
│ Burn  short(5m) 142× ███████████|  long(1h) 142× [sustained] · 11.8× if clean prior │
│ Tiers: 1 ✔  2 ✔  3 ✔  4 ✔     Budget used 1.64% · remaining 98.36%   reading: corr. │
├ 2 ATTRIBUTE ─────────────────────────────────────────────────────────────────────────┤
│ CAUSED BY  DestinationRule/ledger-service                                           │
│   maxConnections 200 → 20 · http1MaxPendingRequests 1024 → 10                       │
│   commit a41f9c2 · farhana.akter (human) · 10 min ago                               │
│ Mechanism UO on payments-api → ledger-service · ledger SERVER spans healthy         │
│ Evidence [MET-A4] [LOG-A1] [SPN-A3] [CFG-014]                                       │
│ Ruled out: 7c21e0b 100→200 (increase cannot overflow)                               │
│ ┌ AI ───────────────────────────────────────────────────────────────────────────┐   │
│ │ Intent: deliberate_mitigation? cues "hotfix", "during freeze"                  │   │
│ │ Unknowns: was ledger overloaded by another caller?                             │   │
│ └────────────────────────────────────────────────────────────────────────────────┘   │
├ 3 DECIDE ────────────────────────────────────────────────────────────────────────────┤
│ Plan: 1 roll_back DestinationRule/ledger-service maxConnections → 200               │
│       idempotent · reversible · 1 object · needs L2                                  │
│ Safety: [human_recency ✖] [emergency ✔] [self_heal ✔] [target ✔] [reversible ✔]    │
│         [blast ✔] [autonomy ✖] [approval ✖]                                          │
│   ✖ human_recency: farhana.akter changed this 10 min ago (hold 30 min)              │
│ [Approve] [Reject] [Edit]   rationale: ____________                                  │
├ 4 ACT + VERIFY ──────────────────────────────────────────────────────────────────────┤
│ [Execute] [Submit again]   Cause removed ○   Symptom resolved ○   [Close] (disabled) │
├ 5 HISTORY ───────────────────────────────────────────────────────────────────────────┤
│ 02:05 pipeline incident_detected · 02:05 pipeline cause_attributed · ...  [Trajectory]│
└──────────────────────────────────────────────────────────────────────────────────────┘
```

### 4.3 Settings `/settings`
```
Objective  [ 99.0 ────●──── 99.99 ]  99.9%     Reading (●corrected ○original)
Long-window assumption (●sustained ○clean prior)
Exclusions  [✔] canary-route  [✔] mesh-local-rate-limit  [✔] retried-attempt
AI brain   (○rules ●llm ○fault)
Autonomy   retry L3 · refresh L3 · circuit_break L3 · roll_back L2 · open_revert_pr L1
KILL SWITCH [ OFF ]
```

---

## 5. States

| State | Show |
|---|---|
| Loading | Skeleton rows; never a blank page |
| Pipeline running | Section header spinner + "step 4/10: attribute" |
| Empty | "No incidents yet. Run a scenario above." |
| API down | Top red bar "API unavailable · showing last data from hh:mm" |
| AI down | Grey AI block "AI unavailable → rules used · manual review" |
| Kill switch on | Full-width amber bar "Kill switch ON: agent observe-only (L0)" |
| Degraded | Mode chip "degraded: read-only" and execute buttons disabled |

---

## 6. Copy rules

- Use plain verbs: "Held", "Refused", "Escalated", "Approved by", "Flagged, not followed".
- Every refusal says **who / what / when / why**: "human_recency: tanvir.ahmed changed this 22 min ago (hold 30 min)".
- Never say "the AI decided". Say "AI suggests" or "AI reading". Rules "decide".
- Show times in **BST (UTC+6)** with the label "BST".
- Don't show percentages that the AI produced. Only computed numbers.

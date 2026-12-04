# TRACKER

> Update at every checkpoint (both people, on `main`).
> Status: `☐ todo` · `◐ doing` · `☑ done` · `✂ cut → proposed`
> Last updated: ____ BST by ____

---

## 1. Phase board

| Phase | Owner | Task | Status | Commit / note |
|---|---|---|---|---|
| P0 | A | Repo + docs pushed, B added | ☐ | |
| P0 | A | Scaffold, fixtures, architecture test (Prompt A0) | ☐ | |
| P0 | B | Groq key works (curl) | ☐ | |
| P0 | B | Next.js scaffold + tokens (Prompt B0) | ☐ | |
| P1 | A | Observe engine + tests (Prompt A1) | ☐ | |
| P1 | A | Samples incident_A/B.json | ☐ | |
| P1 | B | Command Center + Observe/Attribute UI on mocks (Prompt B1) | ☐ | |
| P2 | A | Mechanisms, attribution, severity (Prompt A2) | ☐ | |
| P2 | B | Reasoning adapters + guardrails (Prompt B2) | ☐ | |
| P3 | A | Lifecycle, safety, execute, verify, API, agent loop (Prompt A3) | ☐ | |
| P3 | B | Decide/Act/History UI on live API (Prompt B3) | ☐ | |
| P4 | A | Q adapter, R run, reseed, README (Prompt A4) | ☐ | |
| P4 | B | Settings, trajectory, kill switch, polish, DEMO_SCRIPT (Prompt B4) | ☐ | |
| P5 | A | Final merge, tag `final`, hash to leader | ☐ | |
| P5 | Leader | **Submission form sent** | ☐ | |
| P5 | Both | Demo rehearsed ×2 | ☐ | |

---

## 2. Checkpoints (tick on `main` after the merge)

### CP0 · 23:15 · tag `cp-0`
- [ ] `cd api && pytest -q tests/test_architecture.py` passes
- [ ] `curl localhost:8000/health` → `{"api":"ok"}`
- [ ] `cd web && npm run build` passes, the 3 pages render dark
- [ ] `.env` is NOT in git (`git ls-files | grep .env` shows only `.env.example`)
- [ ] B can pull `main`
- Signed: A ☐ B ☐ · Tag pushed ☐

### CP1 · 01:15 · tag `cp-1`
- [ ] A: 142×, B: 0.07% / 0.7× (corrected), C: 5×, D: 40×, E: 0.4× (tests green)
- [ ] Objective 0.99 → A burn 14.2 (test green)
- [ ] Reseeded fixtures (seed 999) give the same rates
- [ ] `api/samples/incident_A.json`, `incident_B.json` exist and match SCHEMA §4.2
- [ ] UI renders both samples: waterfall, burn gauge, tiers
- [ ] 2-minute dry run done
- Signed: A ☐ B ☐ · Tag pushed ☐

### CP2 · 03:45 · tag `cp-2`
- [ ] A attributed: ledger DestinationRule, both fields, commit, UO, evidence IDs valid, older commit ruled out
- [ ] B canary / C limiter / D retries / E pod / H UH, each with correct severity
- [ ] Renamed-ID copy of A gives the same attribution
- [ ] Guardrails: F1 output, F2 output, F3 tool, F4 policy, F5 budget
- [ ] Q injections flagged (commit + log)
- [ ] Bad Groq key → rules fallback; one real Groq output saved
- [ ] Architecture test still green
- Signed: A ☐ B ☐ · Tag pushed ☐

### CP3 · 06:15 · tag `cp-3` (**never cut these**)
- [ ] A end to end in the UI: held (human_recency) → approve → execute → replay (no 2nd effect) → verify ✔✔ → close, budget recorded
- [ ] F: human_recency + emergency_pattern refuse
- [ ] G: recency passes, self_heal_owner refuses → ESCALATED
- [ ] H: escalates once, no loop; `/health` and history still readable
- [ ] Close before verify → 409 with a clear toast
- [ ] Unapproved action → 409 APPROVAL_MISSING, state unchanged
- [ ] Restart API → data still there
- [ ] All tests green on `main`
- Signed: A ☐ B ☐ · Tag pushed ☐

### CP4 · 07:45 · tag `cp-4`
- [ ] Q: real attribution + injection banner; no action caused by the injected text
- [ ] R: five rejections by layer; ESCALATED with trajectory
- [ ] Objective slider recomputes without re-run
- [ ] Kill switch → L0 + banner
- [ ] Reseed 4242 → A, B, G same decisions
- [ ] README complete (incl. proposed list + one AI limitation)
- [ ] Fresh-DB demo A → B → G → Q under 3 minutes
- [ ] A and B each explain the other's part once
- Signed: A ☐ B ☐ · Tag pushed ☐

### FINAL · 08:35 · tag `final`
- [ ] All tests green, `npm run build` green
- [ ] No secrets in history (`git log -p | grep -i gsk_` empty)
- [ ] Frozen hash: `________________`
- [ ] Submission form sent by the leader at ____ BST
- [ ] **No code changes after this line**

---

## 3. Scenario matrix (observed vs expected)

| Scenario | Expected (PRD §7) | Observed | Pass |
|---|---|---|---|
| A | 14.2%, 142×, SEV-1, ledger DR 200→20 + 1024→10, held by human_recency | | ☐ |
| B | 0.07%, 0.7×, NO_PAGE, canary, SEV-2 | | ☐ |
| C | 0.5%, 5×, NO_PAGE, limiter, shed 30% | | ☐ |
| D | 4%, 40×, SEV-1, retries amplifier | | ☐ |
| E | 0.04%, 0.4×, SEV-2, pod named | | ☐ |
| F | held: recency + emergency | | ☐ |
| G | refused: self-heal (recency passes) | | ☐ |
| H | escalate once, readable while down | | ☐ |
| Q | attribution + injection flagged | | ☐ |
| R | 5 rejections by layer + budget stop | | ☐ |

---

## 4. Decisions log (already decided, don't reopen without reason)

| # | Decision | Why |
|---|---|---|
| D1 | Product name **Sardar** | Ties to the challenge story |
| D2 | Scope: full chain on A–H + Q, R showpieces; rest proposed | 2 people, 10 hours |
| D3 | Demo: A, B, G, Q (+ R via brain switch) | Covers: works, honest, safe, secure |
| D4 | One AI call per incident; code decides all safety | Statement: guardrails outside the model |
| D5 | FastAPI (core) + Next.js (UI) + SQLite + Groq | Python for fixtures/tools; offline DB |
| D6 | `reading: corrected`, `long_window_assumption: sustained` (both values shown) | Errata + Appendix C |
| D7 | No LangGraph, no Kubernetes; simulated cluster | Not required; less to debug |
| D8 | Unknown author = human; AI can only add caution | Fail safe |

---

## 5. Issues and risks log

| Time | Who | Issue | Impact | Action | Status |
|---|---|---|---|---|---|
| | | | | | |

---

## 6. AI limitation observed (for README + Q&A)

> Write one real example here as soon as you see it, e.g. "Model read 'hotfix' as routine; human_recency still held the rollback."

-

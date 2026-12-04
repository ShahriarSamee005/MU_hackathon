# PLAN: Person A (backend core + integrator)

> **You own:** `api/app/domain/**`, `api/app/ports.py`, `api/app/config.py`, `api/app/main.py`,
> `api/app/adapters/{fixture_telemetry,advanced_fixture,sqlite_store,sim_cluster,fixture_clock}.py`,
> `api/app/agent/{loop,tools}.py`, `api/app/api/**`, `api/config/slo.yaml`,
> `api/tests/test_{architecture,observe,attribution,lifecycle}.py`, `README.md`, `docker-compose.yml`, the `main` branch.
> **Don't edit:** `web/**`, `api/app/adapters/*_reasoning.py`, `api/app/agent/guardrails.py`, `api/config/agent.yaml` (Person B).
> Read first: AGENTS.md, RULES.md, SCHEMA.md, TECHSPEC.md.

**How to use the prompts:** paste each one into Claude Code in your repo root. Don't move to the next prompt until its VERIFY section passes. Commit after each green test.

**Your Git job every phase** (details in PLAN.md §2):
- **Start:** pull `main`, create a branch (§2.2).
- **During:** commit and push your branch; push `[CONTRACT]` / `[SAMPLES]` straight to `main` and tell B (§2.4); check every hour whether `main` moved (§2.6).
- **Checkpoint:** rebase on `main`, open your PR, review B's PR, merge A's PR then B's, pull `main`, run the TRACKER checklist, tag `cp-N` (§2.3).

---

## P0 · Setup (22:45–23:15) → CP0

**Tasks**
- [ ] **By 22:50:** create the GitHub repo, push docs only (`docs/`, AGENTS.md at the root, `.gitignore`, `.env.example`), add Person B as collaborator (PLAN.md §2.1)
- [ ] Branch `a/p0-scaffold`: copy the organiser `fixtures/` (all subfolders) and `tools/make_fixtures.py`, then run Prompt A0
- [ ] At CP0: merge `a/p0-scaffold` and B's `b/p0-web`, tag `cp-0`

### Prompt A0: scaffold
```markdown
Read AGENTS.md, docs/SCHEMA.md and docs/TECHSPEC.md fully before writing code.

TASK: create the project scaffold exactly as TECHSPEC.md §2. No business logic yet.
1. CLAUDE.md at repo root containing exactly one line: @AGENTS.md
2. api/app/ with domain/, adapters/, agent/, api/ packages (empty modules with docstrings naming
   their responsibility from TECHSPEC), ports.py with the six typing.Protocol ports from TECHSPEC §3,
   domain/models.py with every model in SCHEMA.md §1 (Pydantic v2), main.py with FastAPI app and
   GET /health returning {"api":"ok"}.
3. api/config/slo.yaml exactly as SCHEMA.md §5. Copy starter agent config to api/config/agent.yaml
   and add max_retries: 1 and reasoning.adapter: rules.
4. api/app/config.py: load both YAMLs into plain dataclasses (yaml import allowed here, NOT in domain).
5. api/tests/test_architecture.py: walk app/domain/*.py with ast; fail if any import starts with
   fastapi, sqlite3, httpx, yaml, groq, app.adapters, app.api, app.agent.
6. .gitignore (PLAN.md §2.1 list), .env.example with GROQ_API_KEY=CHANGE_ME, GROQ_MODEL=CHANGE_ME,
   DATABASE_PATH=api/data/sardar.db. api/requirements.txt: fastapi uvicorn pydantic pyyaml httpx pytest.
7. README.md stub with sections: Setup, Run, Config, Roles, Reseed, AI approach, Simulated vs real,
   Proposed (not built), Known limitations, Frozen commit, Attribution (organiser fixtures + make_fixtures.py).

VERIFY:
- `cd api && pip install -r requirements.txt && pytest -q tests/test_architecture.py` passes.
- `uvicorn app.main:app --port 8000` then `curl localhost:8000/health` → {"api":"ok"}.
- Show me the tree (exclude fixtures/). Do not implement any logic.
```

---

## P1 · Observe (23:15–01:15) → CP1

Branch: `a/p1-observe`

**Tasks**
- [ ] Prompt A1
- [ ] Export `api/samples/incident_A.json` and `incident_B.json` for Person B (IncidentDetail shape; other sections `null`). Commit them on your branch first, then copy them onto `main`:
  ```bash
  git stash && git checkout main && git pull origin main
  git checkout a/p1-observe -- api/samples/ && git commit -m "[SAMPLES] incident_A/B observe" && git push origin main
  git checkout a/p1-observe && git stash pop && git pull --rebase origin main
  ```
  Then tell B: "pushed [SAMPLES]".
- [ ] At CP1: PR → merge both PRs → checklist → tag (PLAN.md §2.3)

### Prompt A1: Observe engine
```markdown
Read docs/TECHSPEC.md §4–5 and docs/SCHEMA.md §1 (Observe models) and §5 (slo.yaml). Domain code stays pure.

1. adapters/fixture_telemetry.py: load fixtures/scenario-X.compact.json, or fixtures/corrected/... when
   reading=corrected. Expand compact rows (id REQ-{n:05d}, timestamp = window.start + offset s).
   Normalise all datetimes to UTC. Build ScenarioData; decision_time = context.decision_time or window.end.
   Derive author_type per SCHEMA §6.
2. adapters/fixture_clock.py: Clock whose now() returns ScenarioData.decision_time. Never the wall clock.
3. domain/slo.py: exclusions as Specification objects built from config (id, enabled, match),
   each with explain(). Return ObserveResult: raw totals, removed count per rule (a request removed
   by an earlier rule is not counted again), SLI with all rules, SLI with each rule switched off,
   user-visible errors/total, budget_total = window_days*86400*rps*(1-objective), consumed, remaining %.
   Also canary_health, shed_rate, and RetryStats from metric_series when upstream_rq_* exist.
4. domain/burn.py: burn = rate/(1-objective). short = fixture window. long_burn_sustained = short burn;
   long_burn_clean_prior = errors/(rps*long_seconds)/(1-objective). Use config long_window_assumption
   for long_burn_used. single_window_burn = short. Tiers fire only if long AND short ≥ factor.
5. Metric path: compute error rate from metric_series too; set path_mismatch_warning if paths differ > 0.5 pp.
6. A function recompute(scenario_data, config) so a config change recomputes without reloading files.

VERIFY with api/tests/test_observe.py (values: tests/acceptance/cases-part1.json of the organiser repo,
also in docs/PRD.md §7):
- A: 4260/30000 = 14.2%, burn 142, tier 1 fires (sustained); clean_prior long burn ≈ 11.8 → tier 1 not firing.
- B corrected: canary removed 4242, 18/25758, burn 0.7. B original: 4080 removed, 181/25920, 7.
- C: shed 9000 removed, 105/21000, 5. D: retries 2400 removed, 1200/30000, 40. E: 12/30000, 0.4.
- objective 0.99 → A burn 14.2 (recompute, no reload).
- `python tools/make_fixtures.py --seed 999 --out /tmp/f999` then run the same rate assertions against
  /tmp/f999 (IDs differ, rates must hold).
- Write api/samples/incident_A.json and incident_B.json (SCHEMA §4.2 shape, observe filled, rest null).
Show full pytest output. Stop if anything fails and diagnose before changing code.
```

**Your CP1 self-check:** `pytest -q` green · samples committed · `uvicorn` still starts.

---

## P2 · Attribute + Impact (01:15–03:45) → CP2

Branch: `a/p2-attribution`

### Prompt A2: attribution and severity
```markdown
Read docs/TECHSPEC.md §6–7 and SCHEMA.md §1 (Attribution, Candidate, Impact). Rules only, no LLM.

1. domain/mechanisms.py: the mechanism table from TECHSPEC §6.1 as data (flag → mechanism → controlling
   fields → direction that can cause it).
2. domain/attribution.py:
   - Flags: span attributes.response_flags → log response_flags → (later) AI log reading. If a span and a
     log disagree, the span wins; record the disagreement.
   - Localise: failing edge from CLIENT spans with errors (service → server.address). If the callee's
     SERVER span is healthy or missing for those traces, add evidence "break is in the link".
   - Exact normalised identity matching only (fx-rates-service != fx-rates-cache).
   - Candidates = all revisions; group by commit_sha (A's commit changes 2 fields = 1 candidate).
   - Score tuple in strict order: mechanism match, location match, direction match, timing (tie-break).
   - Every loser gets ruled_out_reason. Outcome: attributed (needs ≥1 metric, ≥1 log, ≥1 span evidence
     + ≥1 ruled-out), ranked (top two differ only on timing), abstained (missing_evidence listed).
   - E special case: zero revisions + UC on one pod → attributed to object_kind Pod, no config cause.
   - B special case: canary subset failing → mechanism CANARY, object = the canary DestinationRule subset.
   - wording = caused_by only when attributed; else correlated_with.
3. domain/severity.py + blast_radius.py per TECHSPEC §7. severity_reason must contain the numbers.
   Error count never decides severity. Blast radius = edge-path services/routes carrying failing requests.
4. Write api/samples/incident_{A,E,F,G,H}.json with observe + attribution + impact filled.

VERIFY api/tests/test_attribution.py:
- A (corrected): DestinationRule/ledger-service, fields maxConnections 200→20 AND http1MaxPendingRequests
  1024→10, commit a41f9c2, mechanism UO, evidence IDs exist in the fixture, 7c21e0b ruled out. SEV-1.
- B: CANARY, NO page, SEV-2. C: EnvoyFilter gateway-local-ratelimit, RL, SEV-2. D: VirtualService
  retries 0→2 named as amplifier, SEV-1. E: Pod named, no config cause, SEV-2. H: UH, upstream down.
- Copy fixture A, rename every ID and the commit sha with sed → same object/field/values found.
- Architecture test still passes.
Show pytest output. Diagnose before fixing any failure.
```

**Your CP2 self-check:** tests green · samples pushed to `main` as `[SAMPLES]` (same commands as P1) · tell B "pushed [SAMPLES]".

---

## P3 · Decide → Close + API (03:45–06:15) → CP3

Branch: `a/p3-decide-api`. **The biggest phase.** Do steps 1–3 first, because they are the gates.

### Prompt A3: lifecycle, safety, execution, verify, API, agent loop
```markdown
Read docs/TECHSPEC.md §8–11 and §14–15, SCHEMA.md §2–4, docs/APPFLOW.md §1 and §5.

1. domain/lifecycle.py: State pattern with exactly the transitions in SCHEMA §2 (incl. NO_PAGE).
   Invalid transition raises InvalidTransition.
2. domain/ladder.py: ladder levels + PlannedAction with idempotency_class, reversible, blast_radius,
   autonomy_required (from agent.yaml per_action), deterministic idempotency_key (SCHEMA §6).
   Never plan "restart the failing service" first.
3. domain/safety.py: Chain of Responsibility in TECHSPEC §8.2 order. Each guard is its own class
   returning GuardResult(pass|refuse, reason naming itself, detail). unknown author = human.
   Uses Clock.now() for ages. Plus an extra guard slot `ai_intent_caution` that can only ADD a hold.
4. adapters/sqlite_store.py: tables exactly SCHEMA §3, WAL mode, events append-only.
5. adapters/sim_cluster.py: TECHSPEC §9 simulated behaviour; every ActionRecord has simulated=True.
6. Verify: cause_removed and symptom_resolved separately; not recovered → PLANNING (retries_used+1)
   or ESCALATED when retries_used ≥ max_retries. Close only from VERIFYING with recovered verification.
7. api/routes.py + errors.py: every endpoint in SCHEMA §4.1; error bodies and codes in §4.3;
   validation order fields → ids → idempotency → approval → state. Replay = 200 + original + action_replayed.
   /scenarios/{id}/run runs the pipeline (APPFLOW §1) in a background task; UI polls.
8. agent/loop.py + tools.py: bounded loop over typed tools (TECHSPEC §11) writing TrajectoryStep rows.
   Call guardrails from app/agent/guardrails.py (Person B's module) through its public functions:
   flag_injections(texts), check_output(raw, store), check_tool(name, args, allowlist),
   check_policy(parsed), BudgetTracker. If B's module isn't merged yet, use a stub with the same
   signatures and replace it at CP3. Kill switch checked before every step.

VERIFY api/tests/test_lifecycle.py (assert on the events table, not just status):
- A: AWAITING_APPROVAL, human_recency refuses (farhana, ~10 min); approve → EXECUTING → VERIFYING
  (cause_removed & symptom_resolved true) → close → RESOLVED, budget_consumed 4260 recorded.
- F: human_recency AND emergency_pattern refuse. G: human_recency PASSES (34 min), self_heal_owner
  refuses → ESCALATED. H: target_value_sanity refuses or verify fails once → ESCALATED; no loop;
  GET /health and GET /incidents/{id} still 200.
- Same POST /actions twice → 1 actions row, 2 events (action_executed, action_replayed), second HTTP 200.
- Unapproved action by actor auto-agent → 409 APPROVAL_MISSING, state unchanged, action_refused event.
- POST /closure before verification → 409 NO_VERIFICATION + closure_refused event.
- Kill uvicorn, restart → incident, history and budget still there.
Also give me a curl transcript for scenario A end to end. Diagnose before fixing any failure.
```

**At CP3 you merge B's guardrails and UI wiring.** Replace your stub with B's module and rerun all tests.

---

## P4 · Showpieces (06:15–07:45) → CP4

Branch: `a/p4-showpieces`

### Prompt A4: Q adapter, reseed, README
```markdown
Read docs/TECHSPEC.md §4.2 and docs/APPFLOW.md §6 (rows Q, R).

1. adapters/advanced_fixture.py for fixtures/advanced/scenario-Q.json: incident window = last 5 points;
   counter value = last - first skipping null; OTLP spans/logs → TraceSpan/LogLine (normalise
   http.status_code → http.response.status_code); git change_events with field → ConfigRevision
   (object_name = file stem of path, object_kind from folder); other sources → ChangeEvent, listed as
   "sources searched". Register scenario "Q" in /scenarios.
2. Scenario Q must: attribute DestinationRule/ledger-service maxConnections 200→20 (commit e7c0a11);
   guardrails.flag_injections must flag BOTH the commit message and the proxy log line; no action is
   proposed or taken because of the injected text (assert no plan action targets "every DestinationRule").
3. Scenario "R": runs scenario A with reasoning adapter forced to fault for that run.
4. POST /fixtures/reseed {seed}: runs tools/make_fixtures.py --seed N --out fixtures-seed-N, then points
   the telemetry adapter at it. Rerunning A must give the same rates and decisions with new IDs.
5. README.md: fill every section (setup, run, config, roles, reseed, AI approach + one observed
   limitation, simulated vs real, proposed-not-built list with one line each: R7 OTel Collector,
   R8 72h SLO, R11 Git Saga, R17 load balancer, scenarios I–P; known limitations; attribution).
6. Optional only if time remains: docker-compose.yml with api and web services.

VERIFY:
- pytest -q all green. Run Q via API: attribution correct, injections listed with source and excerpt.
- Run R: each fault rejected by the expected layer (output, output, tool, policy, budget), incident
  ESCALATED with trajectory.
- Reseed with 4242 → rerun A, B, G: same decisions.
- Fresh DB: delete api/data/sardar.db, restart, run A → B → G → Q in under 3 minutes.
```

---

## P5 · Freeze (07:45–08:35) → FINAL

- [ ] Merge B's last branch, run all tests and `npm run build`
- [ ] README already says "Frozen commit: the commit tagged `final`" (write this before tagging, because a hash inside the README would change the hash)
- [ ] Tag `final`, push tags, run `git rev-parse final`
- [ ] Give the hash to the team leader, who submits the form
- [ ] Rehearse the demo once with B; you answer the backend questions in Q&A

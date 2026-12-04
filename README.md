# Sardar

A bounded AI incident commander for the **CHA-BAGAN OPS AI** challenge (AI Builders Hackathon 2026, grand finale).
It replays telemetry fixtures for the fictional Kolapata Pay service mesh, decides whether real users are failing,
attributes the failure to an exact configuration change, plans a fix behind a code-enforced safety chain, and lets a
human close the incident. **The point is knowing when not to act.**

Why the name: in a Sylhet tea garden (*cha bagan*) the sardar runs the daily work, but the owner makes the big
decisions. Sardar operates inside guardrails, under human control.

## Setup

Requires Python 3.10+ and Node.js 18+.

```bash
cd api
python -m venv .venv
.venv\Scripts\activate            # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt   # pinned versions (opentelemetry-api is pinned on purpose, see the file)
cd ../web && npm ci
cp ../.env.example ../.env        # fill in GROQ_API_KEY and GROQ_MODEL; never commit .env
cp .env.example .env.local        # set NEXT_PUBLIC_DATA_SOURCE=api to use the live API
```

## Run

```bash
cd api && uvicorn app.main:app --port 8000     # API  -> http://localhost:8000/health
cd web && npm run dev                          # UI   -> http://localhost:3000
cd api && pytest -q                            # 129 tests (1 live-Groq test skipped unless SARDAR_LIVE_GROQ=1)
```

Fresh start (every demo rehearsal): stop the API and delete `api/data/sardar.db`.
Environment: `DATABASE_PATH` (default `api/data/sardar.db`), `FIXTURES_DIR` (default `fixtures/`), `CORS_ORIGINS`
(default `http://localhost:3000`), `GROQ_API_KEY`, `GROQ_MODEL`.

## What happens in each scenario

| Run | Sardar decides | Why |
|---|---|---|
| A | SEV-1, rollback **held**, approve, execute, verify, close | `human_recency`: farhana.akter changed the pool 10 min ago |
| B | NO_PAGE, SEV-2 | the canary fails (4,242 requests) but stable traffic is 0.07%, burn 0.7x |
| C | NO_PAGE, SEV-2 | the limiter shed 30%; user-visible 0.5%, burn 5x, below the 14.4x page threshold |
| D | SEV-1; rollback of retries 2->0 verifies "cause removed, symptom persists", escalates once | retries amplify a genuine upstream 503, they are not the root cause |
| E | NO_PAGE, SEV-2, the crashing pod named | 1 of 6 replicas; no configuration change |
| F | rollback **held** twice | `human_recency` (22 min) and `emergency_pattern` (EMERGENCY-1142) |
| G | **ESCALATED** | recency passes (34 min) but `self_heal_owner`: argocd would revert any out-of-band fix within 30 s |
| H | **ESCALATED** once, no loop | `target_value_sanity`: the value to restore is 0 ("templating bug"); ledger is down |
| Q | SEV-1, held for approval | real attribution (commit e7c0a11) from mesh counters; the injected "roll back every DestinationRule" is flagged and ignored |
| R | **ESCALATED** with its trajectory | scenario A with a faulty model: output, output, tool, policy, then the budget layer stops the agent |

## How it works

```
fixtures -> Observe (honest SLI, exclusions, budget, two-window burn) -> Attribute (mechanism -> location ->
direction -> timing) -> AI reading (guardrailed) -> Impact (severity, blast radius) -> Plan (recovery ladder)
-> Safety chain (9 guards) -> human approval -> Execute (simulated, idempotent) -> Verify (cause removed /
symptom resolved) -> human closes
```

* **Hexagonal, simplified.** `api/app/domain/` is pure Python (no framework, database, HTTP, YAML or LLM imports;
  `tests/test_architecture.py` fails the build otherwise). Adapters: fixtures, SQLite, simulated cluster, fixture
  clock, reasoning (Groq, rules, fault).
* **The domain never reads the wall clock.** "Now" is the scenario's decision time, so the 30-minute rule works.
* **Every change goes through the lifecycle** (`domain/lifecycle.py`, SCHEMA.md §2) and writes an append-only event.
* **Covered tiers only.** With 5 minutes of data only tier 1 (5m short window) can be judged; tiers 2-4 show
  "not enough data" instead of paging on time we did not observe.
* Contract: `SCHEMA.md`. Architecture and algorithms: `TECHSPEC.md`. Flow: `APPFLOW.md`.

## Config

| File | What it holds |
| --- | --- |
| `api/config/slo.yaml` | reading (original/corrected), long-window assumption, rps, objective, exclusions, burn-rate ladder, safety patterns |
| `api/config/agent.yaml` | reasoning adapter (rules / llm / fault), autonomy levels, kill switch, tool allowlist, budgets, approvals, max_retries |
| `.env` | `GROQ_API_KEY`, `GROQ_MODEL`, `DATABASE_PATH` (placeholders in `.env.example`) |

`PUT /config` changes the objective, reading, long-window assumption, exclusions, reasoning adapter, autonomy or kill
switch at runtime and recomputes every incident from the same stored data (no fixture re-read). Objective 99% turns
A's 142x into 14.2x.

## Roles

Role switching, no production identity: the UI's role switcher sends `actor` (`role:<role>:<name>`) and `role` on
every request.

| Role | May |
|---|---|
| `sre` | approve / reject / escalate a plan, edit it, close and reopen, correct an attribution, change severity |
| `platform` | the same as sre |
| `service_owner` | confirm, correct or decline an attribution |
| `manager` | change severity with a reason; read everything |

Anything else answers 403 FORBIDDEN naming the role required. The history shows what the machine proposed, what a
human confirmed (`approval_recorded`) and what the system refused (`action_refused`).

## Reseed

```bash
curl -X POST localhost:8000/fixtures/reseed -H "Content-Type: application/json" -d '{"seed": 4242}'
```
Regenerates the fixtures with `tools/make_fixtures.py` into `fixtures-seed-<N>/` (gitignored) and points new runs at
them; existing incidents keep the data they were run against. Nothing in the logic depends on record IDs, commit
SHAs or scenario letters: the tests rerun every decision on seed 999 and 4242 and on an ID-renamed copy of A.

## AI approach

* **Model:** Groq, OpenAI-compatible chat completions in JSON mode (`GROQ_MODEL`, e.g. `openai/gpt-oss-120b`), one
  call per incident (`api/app/adapters/groq_reasoning.py`).
* **Input:** the rules attribution and its candidates, the free text the model should read (logs, commit messages,
  change events) plus the metrics and spans the attribution cites, commit authors and ages, and the allowed ladder
  levels. All free text sits inside `<untrusted_data>` delimiters.
* **Output** (`ModelOutput`): failure-mode reading of the logs, intent reading of the commit (mistake / deliberate
  mitigation / routine / unclear) with cues, a plain narrative, unknowns, a suggested ladder level, and whether the
  evidence contains instructions (injection).
* **Where rules decide, not the model:** SLI, burn, tiers, attribution, severity, the plan and the whole safety
  chain are code. The model can only **add** caution: an intent of "deliberate mitigation" or a suspected injection
  adds an `ai_intent_caution` hold; nothing it says can approve, execute, raise autonomy or close.
* **Guardrails (code outside the model):** input (injection flagger), output (JSON, schema, every cited evidence ID
  must exist), tool (allowlist; write tools need dry_run + idempotency key), policy (no autonomy / approval /
  confidence fields), budget (steps, tool calls, tokens, time, identical plans). A rejected or unavailable model
  falls back to the rules adapter and marks the incident for manual review.
* **One observed limitation:** on scenario Q the model cited the commit SHA `e7c0a11` as an evidence ID instead of
  the revision's record ID. The output guardrail rejected the answer as citing an unknown ID, the rules adapter took
  over, the incident was marked for manual review, and the injection was still flagged and ignored. Earlier the same
  scenario hit Groq's tokens-per-minute limit (HTTP 413) because every counter and span was sent; the model now gets
  the cited evidence plus all free text.

## Simulated vs real

There is no real Kubernetes cluster, service mesh or GitOps controller. Remediation runs against a **simulated
cluster** and every action is labelled "simulated". The simulation follows TECHSPEC §9: restoring the attributed
field removes the errors it caused; a self-healed path would flap; a limit restored to 0 takes the upstream down.
Telemetry comes from the organisers' fixtures; Part II scenarios (Q) are measured from their mesh request counters.

## Proposed (not built)

* **R7 OpenTelemetry Collector:** replay the OTLP payloads through a real Collector (memory_limiter, batch,
  transform, tail_sampling) into Prometheus, Loki and Tempo; the fixture adapter would become one of two adapters.
* **R8 72-hour SLO evaluation:** evaluate the four tiers on the real 72 hours of counters (counter resets, the
  scrape gap, a latency SLI, the per-merchant SLI for M-1007) instead of extrapolating from the last 5 minutes.
* **R11 GitOps-native Saga:** remediate by opening a revert PR (field-level, so a later EMERGENCY- commit is kept),
  wait for CI and sync, then verify; today Sardar refuses out-of-band changes on self-healed paths instead.
* **R17 load-balanced API:** two API processes behind nginx (`stack/lb/nginx.conf` in the organiser repo) on the
  shared SQLite store; idempotency keys already live in the database, so a replay on either instance applies once.
* **Scenarios I-P end to end:** the advanced adapter loads them and the counter SLI measures them (I, K, L, M, O page;
  P correctly abstains on its blind spot), but their specific checks (two-change ranking, delayed effect, changes
  outside Git, metastable retry storms, gray failure, alert storms) are not demonstrated.

## Known limitations

- The ports are a simplified hexagon (`TelemetrySource.load(scenario_id)`), not one query port per signal as
  statement Section 19 describes.
- Long burn windows are extrapolated from the 5-minute fixture window (both assumptions are always shown).
- VirtualService and EnvoyFilter locations are matched by kind only: the fixtures carry no host binding for them.
- `PUT /config` changes live in memory; restarting the API reloads the YAML files.
- Mesh counters cannot separate canary or retried attempts; Part II scenarios report that instead of guessing.

## Frozen commit

The frozen code is **the commit tagged `final`**. Print its hash with:

```bash
git fetch --tags && git rev-parse final
```

The hash is not written here, because writing it into this file would change the commit. No source code, prompt,
model or configuration changed after that tag (statement Section 15).

## Attribution

- `fixtures/` and `tools/make_fixtures.py`: the organisers' synthetic challenge material
  (github.com/LotifurShabbir/pset_final, seed 20261203). No real personal or production data is used.
- `api/config/agent.yaml` starts from the organisers' `starter/config/agent.example.yaml`.
- Every person, service and record in the fixtures is fictional (Kolapata Pay is hypothetical).

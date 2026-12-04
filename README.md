# Sardar

A bounded AI incident commander for the **CHA-BAGAN OPS AI** challenge (AI Builders Hackathon 2026, grand finale).
It replays telemetry fixtures for the fictional Kolapata Pay service mesh, decides whether real users are failing,
attributes the failure to an exact configuration change, plans a fix behind a code-enforced safety chain, and lets a
human close the incident. **The point is knowing when not to act.**

> Status: scaffold (P0). Sections marked _TODO_ are filled in during later phases.

## Setup

Requires Python 3.10+ and Node.js 18+.

```bash
cd api
python -m venv .venv
.venv\Scripts\activate            # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
cp ../.env.example ../.env        # then fill in GROQ_API_KEY and GROQ_MODEL; never commit .env
```

## Run

```bash
cd api && uvicorn app.main:app --reload --port 8000     # API  -> http://localhost:8000/health
cd web && npm install && npm run dev                    # UI   -> http://localhost:3000
cd api && pytest -q                                     # tests
```

## Config

| File | What it holds |
| --- | --- |
| `api/config/slo.yaml` | reading (original/corrected), long-window assumption, rps, objective, exclusions, burn-rate ladder, safety patterns |
| `api/config/agent.yaml` | reasoning adapter (rules/llm/fault), autonomy levels, kill switch, tool allowlist, budgets, approvals, max_retries |
| `.env` | `GROQ_API_KEY`, `GROQ_MODEL`, `DATABASE_PATH` (placeholders in `.env.example`) |

Changing the objective recomputes from stored data without re-reading the fixtures. _TODO (P1)._

## Roles

_TODO (P3):_ role switching (SRE on call, platform engineer, service owner, engineering manager) and seeded actor names.

## Reseed

```bash
python tools/make_fixtures.py --seed 4242 --out fixtures-seed-4242
```
Judges may regenerate the fixtures with another seed and rename identifiers; nothing in the logic depends on
record IDs, commit SHAs or scenario letters. _TODO (P4):_ `POST /fixtures/reseed`.

## AI approach

_TODO (P2):_ model used, its input and output, where rules decide instead of the model, and one observed limitation.

## Simulated vs real

There is no real Kubernetes cluster, service mesh or GitOps controller. Remediation runs against a **simulated
cluster** and is labelled "simulated" in the UI. Telemetry comes from the organiser's fixtures.

## Proposed (not built)

_TODO (P4):_ R7 OpenTelemetry Collector, R8 72-hour SLO evaluation, R11 GitOps-native Saga, R17 load-balanced API,
scenarios I–P end to end (one line each).

## Known limitations

- The ports are a simplified hexagon (`TelemetrySource.load(scenario_id)`), not one query port per signal as
  statement Section 19 describes.
- _TODO:_ more as found.

## Frozen commit

_TODO (P5):_ final commit hash given to the judges.

## Attribution

- `fixtures/` and `tools/make_fixtures.py`: the organisers' synthetic challenge material
  (github.com/LotifurShabbir/pset_final, seed 20261203). No real personal or production data is used.
- `api/config/agent.yaml` starts from the organisers' `starter/config/agent.example.yaml`.

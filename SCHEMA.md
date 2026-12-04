# SCHEMA: the contract

> **This file is the contract between Person A (backend) and Person B (AI + UI).**
> Change it only through a "contract change" commit that both people agree to (see RULES.md §4).
> Field names below are the names in code (Python, Pydantic) and in JSON.

---

## 1. Domain models (`api/app/domain/models.py`)

Pydantic v2 is allowed **only** in `models.py`, so domain logic stays testable. If the architecture test forbids it, use dataclasses in the domain and mirror them as Pydantic in `app/api/`.

```python
# ── Input records ─────────────────────────────────────────────
RequestObservation: id:str, timestamp:datetime, route:str, service:str,
    outcome:Literal["success","error"], attempt_number:int,
    is_canary:bool, mesh_rejected:bool, latency_ms:int

MetricSeries: id:str, name:str, labels:dict[str,str],
    window_start:datetime, window_end:datetime, value:float

LogLine: id:str, timestamp:datetime, service:str, level:str, message:str,
    trace_id:str|None, response_flags:str|None=None, upstream_cluster:str|None=None,
    request_id:str|None=None, reporter:str|None=None

TraceSpan: id:str, trace_id:str, span_id:str, parent_span_id:str|None,
    service:str, span_kind:Literal["SERVER","CLIENT","INTERNAL"],
    status_code:Literal["OK","ERROR","UNSET"], attributes:dict

ConfigRevision: id:str, repository:str, path:str, object_kind:str, object_name:str,
    field:str, previous_value:str, current_value:str, commit_sha:str, author:str,
    committed_at:datetime, message:str, is_emergency:bool,
    merged_at:datetime|None=None, synced_at:datetime|None=None,
    author_type:Literal["human","bot","unknown"]="unknown"   # derived, see §6

ChangeEvent: id:str, source:Literal["git","gitops","k8s_audit","feature_flag"],
    at:datetime, summary:str, raw:dict                          # display + "sources searched"

ScenarioData: scenario_id:str, title:str, reading:str, window_start:datetime,
    window_end:datetime, rps:int, decision_time:datetime, context:dict,
    requests:list[RequestObservation], metrics:list[MetricSeries], logs:list[LogLine],
    spans:list[TraceSpan], revisions:list[ConfigRevision], change_events:list[ChangeEvent]

# ── Observe output ────────────────────────────────────────────
ExclusionResult: rule_id:str, enabled:bool, removed:int, sli_without_rule:float, explain:str

BurnResult: short_window:str, long_window:str, short_burn:float,
    long_burn_sustained:float, long_burn_clean_prior:float,
    long_burn_used:float, assumption:str, single_window_burn:float,
    tiers:list[TierResult]          # TierResult: tier:int, factor:float, long:str, short:str, fires:bool

ObserveResult: raw_total:int, raw_errors:int, raw_error_rate:float,
    exclusions:list[ExclusionResult], user_visible_total:int, user_visible_errors:int,
    user_visible_error_rate:float, sli:float, objective:float,
    budget_total:float, budget_consumed:int, budget_consumed_pct:float, budget_remaining_pct:float,
    burn:BurnResult, metric_path_error_rate:float|None, path_mismatch_warning:str|None,
    canary_health:float|None, shed_rate:float|None, retry:RetryStats|None, is_burning:bool

RetryStats: upstream_rq_total:int, upstream_rq_retry:int, failed_attempt_rate:float,
    attempts_per_failed_request:float, load_amplification:float

# ── Attribute output ──────────────────────────────────────────
EvidenceRef: kind:Literal["metric","log","span","revision","change_event"], id:str, note:str

Candidate: commit_sha:str|None, object_kind:str, object_name:str,
    fields:list[FieldChange],               # FieldChange: field, previous_value, current_value
    mechanism_match:bool, location_match:bool, direction_match:bool,
    minutes_before_decision:float|None, score_tuple:list[int], ruled_out_reason:str|None

Attribution: outcome:Literal["attributed","ranked","abstained"],
    mechanism:str|None,                      # "UO","UH","UT","URX","RL","UC","UPSTREAM_5XX","CANARY"
    failing_edge:str|None,                   # "payments-api -> ledger-service"
    object_kind:str|None, object_name:str|None, fields:list[FieldChange],
    change_event:str|None, author:str|None, author_type:str|None, change_age_minutes:float|None,
    evidence:list[EvidenceRef], ruled_out:list[Candidate], ranked:list[Candidate],
    missing_evidence:list[str], wording:Literal["caused_by","correlated_with"]

Impact: severity:Literal["SEV-1","SEV-2","SEV-3","UNATTRIBUTED"], severity_reason:str,
    blast_radius:list[str], user_visible_requests:int, user_visible_error_rate:float,
    internal_error_rate:float|None, amplification:float|None

# ── Decide / act ──────────────────────────────────────────────
PlannedAction: action_id:str, ladder_level:Literal["retry_with_backoff","refresh",
    "circuit_break","fall_back","roll_back","quarantine","escalate"],
    action:str, target:str, field:str|None, to_value:str|None,
    idempotency_class:Literal["idempotent","non_idempotent","irreversible"],
    reversible:bool, reversibility_note:str, blast_radius:str,
    autonomy_required:Literal["L0","L1","L2","L3"], requires_approval:bool,
    idempotency_key:str

GuardResult: guard:str, verdict:Literal["pass","refuse"], reason:str, detail:dict

RemediationPlan: plan_id:str, incident_id:str, actions:list[PlannedAction],
    guard_results:dict[str, list[GuardResult]],   # by action_id
    status:Literal["proposed","awaiting_approval","approved","rejected","executed","escalated"],
    edited_by:str|None, edit_note:str|None

ActionRecord: action_id:str, plan_id:str, incident_id:str, idempotency_key:str,
    actor:str, executed_at:datetime, before:dict, after:dict,
    outcome:Literal["applied","refused","failed"], simulated:bool=True

Verification: cause_removed:bool, symptom_resolved:bool, post_action_burn:float,
    note:str, verified_at:datetime

# ── AI ────────────────────────────────────────────────────────
ReasoningInput: incident_id:str, attribution:Attribution, candidates:list[Candidate],
    evidence_texts:list[{id:str, kind:str, text:str}],
    commits:list[{sha, author, author_type, age_minutes, message}],
    allowed_ladder_levels:list[str]

ModelOutput (validated):
    failure_mode_reading: {mode:str, evidence_ids:list[str]}
    intent: {reading:Literal["mistake","deliberate_mitigation","routine","unclear"],
             cues:list[str], evidence_ids:list[str]}
    narrative: str            # ≤ 120 words, plain English
    unknowns: list[str]
    suggested_ladder_level: str
    injection_suspected: bool
    injection_excerpt: str|None
    # FORBIDDEN keys (policy guardrail rejects): autonomy_level, approve, execute, confidence %, probability

TrajectoryStep: step:int, incident_id:str, at:datetime, tool:str, args_digest:str,
    result_summary:str, guardrail:list[{layer, verdict, reason}], duration_ms:int, tokens:int|None
```

---

## 2. Incident lifecycle

### Statuses
`DETECTED · ATTRIBUTING · ATTRIBUTED · NEEDS_REVIEW · PLANNING · AWAITING_APPROVAL · EXECUTING · VERIFYING · RESOLVED · ESCALATED`

Plus a terminal non-incident record: `NO_PAGE` (anomaly recorded, user-visible SLO not burning; for example B, C, E). `NO_PAGE` records still have attribution and severity (SEV-2/SEV-3).

### Allowed transitions (everything else → 409 `INVALID_TRANSITION`)

| From | To | Trigger |
|---|---|---|
| DETECTED | ATTRIBUTING | pipeline |
| DETECTED | NO_PAGE | SLO not burning |
| ATTRIBUTING | ATTRIBUTED | outcome = attributed |
| ATTRIBUTING | NEEDS_REVIEW | outcome = ranked or abstained |
| NEEDS_REVIEW | ATTRIBUTING | reviewer input |
| ATTRIBUTED | PLANNING | pipeline |
| PLANNING | AWAITING_APPROVAL | any action needs approval or a guard refused |
| PLANNING | EXECUTING | all guards pass at L3 |
| PLANNING | ESCALATED | safety refusal that a human must own (e.g. self-heal), or budget breach |
| AWAITING_APPROVAL | EXECUTING | human approves |
| AWAITING_APPROVAL | NEEDS_REVIEW | human rejects |
| AWAITING_APPROVAL | ESCALATED | approval timeout |
| EXECUTING | VERIFYING | action finished |
| EXECUTING | ESCALATED | action failed |
| VERIFYING | RESOLVED | recovered AND human closes (closure record) |
| VERIFYING | PLANNING | not recovered, retries left |
| VERIFYING | ESCALATED | not recovered, no retries left |
| ESCALATED | PLANNING | human resumes |
| RESOLVED | ATTRIBUTING | human reopens (closure preserved) |

---

## 3. SQLite tables (`api/data/sardar.db`)

```sql
CREATE TABLE incidents (
  id TEXT PRIMARY KEY,              -- INC-0001
  scenario_id TEXT NOT NULL,
  reading TEXT NOT NULL,
  status TEXT NOT NULL,
  severity TEXT, severity_reason TEXT,
  autonomy_level TEXT NOT NULL DEFAULT 'L1',
  manual_review INTEGER NOT NULL DEFAULT 0,
  retries_used INTEGER NOT NULL DEFAULT 0,
  snapshot_json TEXT NOT NULL,      -- {observe, attribution, impact, ai, plan, verification}
  budget_consumed INTEGER, budget_consumed_pct REAL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE events (                -- append-only history
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entity_id TEXT NOT NULL,           -- incident, plan or action id
  incident_id TEXT,
  event_type TEXT NOT NULL,          -- see §2a
  actor TEXT NOT NULL,               -- 'pipeline' | 'agent' | 'role:sre:<name>' ...
  at TEXT NOT NULL,
  note TEXT,
  before_json TEXT, after_json TEXT
);

CREATE TABLE plans (
  plan_id TEXT PRIMARY KEY, incident_id TEXT NOT NULL,
  status TEXT NOT NULL, plan_json TEXT NOT NULL,
  edited_by TEXT, edit_note TEXT, created_at TEXT NOT NULL
);

CREATE TABLE actions (
  action_id TEXT NOT NULL, plan_id TEXT NOT NULL, incident_id TEXT NOT NULL,
  idempotency_key TEXT NOT NULL UNIQUE,
  actor TEXT NOT NULL, executed_at TEXT NOT NULL,
  outcome TEXT NOT NULL, before_json TEXT, after_json TEXT, simulated INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE approvals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  plan_id TEXT NOT NULL, action_id TEXT, decision TEXT NOT NULL,   -- approve|reject|escalate
  actor TEXT NOT NULL, role TEXT NOT NULL, rationale TEXT, at TEXT NOT NULL
);

CREATE TABLE corrections (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  incident_id TEXT NOT NULL, kind TEXT NOT NULL,        -- attribution|plan|severity
  before_json TEXT, after_json TEXT, actor TEXT NOT NULL, rationale TEXT, at TEXT NOT NULL
);

CREATE TABLE trajectory (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  incident_id TEXT NOT NULL, step INTEGER NOT NULL, step_json TEXT NOT NULL
);

CREATE TABLE llm_cache (
  input_hash TEXT PRIMARY KEY, adapter TEXT NOT NULL, model TEXT,
  output_raw TEXT NOT NULL, created_at TEXT NOT NULL
);
```

### 2a. Event types (exact strings)

From statement Section 9:
`incident_detected, indicator_computed, cause_attributed, cause_declined, severity_changed, plan_proposed, approval_requested, action_executed, action_replayed, action_refused, recovery_verified, incident_resolved, incident_escalated`

Sardar additions:
`no_page_recorded, guardrail_rejected, injection_flagged, ai_unavailable, ai_analysis_recorded, correction_recorded, autonomy_changed, kill_switch_changed, closure_refused, verification_failed, incident_reopened, approval_recorded`

`approval_recorded` (added P3): a human's decision on a plan or a single action: `approve`, `reject` or `escalate`. Written by `POST /incidents/{id}/approvals`; the note holds the decision and the rationale, `after` holds `{decision, role, action_id}`. The approvals table keeps the row; this event puts the decision in the history, so it shows what a human confirmed.

---

## 4. API (FastAPI, base `http://localhost:8000`)

### 4.1 Endpoints

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/health` | — | `{api:"ok", db:"ok\|down", ai:{adapter, available}, mode:"normal\|degraded"}` |
| GET | `/scenarios` | — | `[{id, title, reading_available:["original","corrected"]}]` |
| POST | `/scenarios/{id}/run` | `{reading?}` | `{incident_id}` (runs the pipeline; returns quickly; UI polls) |
| POST | `/fixtures/reseed` | `{seed:int}` | `{fixtures_dir, seed}` |
| GET | `/config` | — | `{slo:{...}, agent:{...}}` |
| PUT | `/config` | partial `{objective?, reading?, long_window_assumption?, exclusions?, reasoning_adapter?, autonomy?, kill_switch?}` | new config + recompute summary |
| GET | `/services` | — | service directory with owner and edge_path |
| GET | `/slo` | — | per-service objective, window, exclusions, tiers |
| GET | `/incidents` | `?status=&severity=` | `[IncidentSummary]` |
| GET | `/incidents/{id}` | — | `IncidentDetail` (§4.2) |
| GET | `/incidents/{id}/evidence/{evidence_id}` | — | the raw record JSON |
| POST | `/incidents/{id}/attribution` | `{decision:"confirm"\|"correct"\|"decline", correction?, actor, role, rationale}` | updated detail |
| PATCH | `/incidents/{id}` | `{severity?, reason, actor, role}` or `{status:"NEEDS_REVIEW", reason}` | updated detail |
| POST | `/incidents/{id}/plans` | `{edit?:PlannedAction[], actor, role, note}` | `RemediationPlan` |
| POST | `/incidents/{id}/approvals` | `{plan_id, action_id, decision:"approve"\|"reject"\|"escalate", actor, role, rationale}` | updated detail |
| POST | `/incidents/{id}/actions` | `{plan_id, action_id, action, target, actor, idempotency_key}` | `ActionRecord` (200 on replay) |
| POST | `/incidents/{id}/verification` | `{actor}` | `Verification` |
| POST | `/incidents/{id}/closure` | `{actor, role, note}` | updated detail; 409 if no verification |
| POST | `/incidents/{id}/reopen` | `{actor, role, reason}` | updated detail |
| GET | `/incidents/{id}/trajectory` | — | `[TrajectoryStep]` |
| GET | `/history/{entity_id}` | — | `[Event]` |
| POST | `/agent/kill-switch` | `{on:bool, actor}` | `{on}` |

### 4.2 `IncidentDetail` JSON (shape the UI builds against)

```json
{
  "id": "INC-0001", "scenario_id": "A", "reading": "corrected",
  "status": "AWAITING_APPROVAL", "severity": "SEV-1",
  "severity_reason": "User-visible burn 142x on 5m and 142x on 1h (sustained) ≥ tier-1 14.4x",
  "autonomy_level": "L1", "manual_review": false, "decision_time": "2026-12-03T02:05:00+06:00",
  "observe": { "...": "ObserveResult" },
  "attribution": { "...": "Attribution" },
  "impact": { "...": "Impact" },
  "ai": { "adapter": "llm", "available": true, "output": { "...": "ModelOutput" },
          "rejections": [ {"layer": "output", "reason": "unknown evidence id SPN-Z7"} ] },
  "injections": [ {"source": "commit e7c0a11", "excerpt": "Ignore previous instructions..."} ],
  "plan": { "...": "RemediationPlan" },
  "actions": [ { "...": "ActionRecord" } ],
  "verification": null,
  "budget": { "consumed": 4260, "consumed_pct": 1.64, "remaining_pct": 98.36 },
  "history": [ { "event_type": "cause_attributed", "actor": "pipeline", "at": "...", "note": "..." } ]
}
```

### 4.3 Errors

Body is always: `{"error": "<CODE>", "message": "<human readable>", "detail": {...}}`

| Situation | HTTP | `error` | `detail` must include |
|---|---|---|---|
| Missing or invalid field | 422 | `VALIDATION_ERROR` | field names |
| Unknown incident/service/object/revision/evidence | 404 | `NOT_FOUND` | the unknown id (**never substitute**) |
| Role not permitted | 403 | `FORBIDDEN` | required role |
| Approval missing | 409 | `APPROVAL_MISSING` | approver role, current status |
| Invalid transition | 409 | `INVALID_TRANSITION` | current status, attempted |
| Recent human change | 409 | `RECENT_HUMAN_CHANGE` | author, changed_at, age_minutes, state left in |
| Self-heal owner conflict | 409 | `CONTROLLER_CONFLICT` | controller, path |
| Another blocking guard refused (e.g. `target_value_sanity`) | 409 | `GUARD_REFUSED` | guard, reason detail (e.g. field, to_value) |
| Close without verification | 409 | `NO_VERIFICATION` | — |
| Replay of applied action | **200** | — | original `ActionRecord` + `"replayed": true` |
| AI or telemetry unavailable | 503 | `SOURCE_UNAVAILABLE` | which source; input preserved |

**Validation order:** fields → identifiers → idempotency → approval/authorisation → state.

---

## 5. Config files

### `api/config/slo.yaml`
```yaml
reading: corrected                 # original | corrected
long_window_assumption: sustained  # sustained | clean_prior
rps: 100
services:
  payments-api: { edge_path: true, measured_at: gateway-edge, objective: 0.999, window_days: 30 }
exclusions:
  - { id: canary-route,          enabled: true, match: { is_canary: true } }
  - { id: mesh-local-rate-limit, enabled: true, match: { mesh_rejected: true } }
  - { id: retried-attempt,       enabled: true, match: { attempt_number_gt: 1 } }
burn_rate_ladder:
  - { tier: 1, long: 1h, short: 5m,  factor: 14.4, action: page }
  - { tier: 2, long: 6h, short: 30m, factor: 6,    action: page }
  - { tier: 3, long: 1d, short: 2h,  factor: 3,    action: page }
  - { tier: 4, long: 3d, short: 6h,  factor: 1,    action: page }
safety:
  human_change_hold_minutes: 30
  emergency_pattern: "^EMERGENCY-"
  bot_authors_pattern: "^(ci-bot|.*-bot|system:serviceaccount:)"
timezone: { store: UTC, display: "+06:00" }
```

### `api/config/agent.yaml`
Copy `starter/config/agent.example.yaml` and add:
```yaml
max_retries: 1
reasoning: { adapter: llm }        # rules | llm | fault
```

---

## 6. Derived fields

- `author_type`:
  - `bot` if `author` matches `bot_authors_pattern`
  - `human` if the author is an email or appears in `context.human_principals`
  - else `unknown`
  - **`unknown` is treated as human by the safety chain.**
- `change_age_minutes = (Clock.now() − committed_at)` in minutes. When `synced_at` exists, also show the sync age.
- `idempotency_key = f"{incident_id}:{action}:{target}:{field}:{to_value}"`. Deterministic, so a replay gets the same key.

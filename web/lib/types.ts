// TypeScript mirror of SCHEMA.md §1 (domain models) and §4 (API shapes).
// SCHEMA.md is the contract: field names here must match it exactly. Datetimes are ISO strings.

export type ISODateTime = string;

// ── Input records ─────────────────────────────────────────────
export interface RequestObservation {
  id: string;
  timestamp: ISODateTime;
  route: string;
  service: string;
  outcome: "success" | "error";
  attempt_number: number;
  is_canary: boolean;
  mesh_rejected: boolean;
  latency_ms: number;
}

export interface MetricSeries {
  id: string;
  name: string;
  labels: Record<string, string>;
  window_start: ISODateTime;
  window_end: ISODateTime;
  value: number;
}

export interface LogLine {
  id: string;
  timestamp: ISODateTime;
  service: string;
  level: string;
  message: string;
  trace_id: string | null;
  response_flags?: string | null;
  upstream_cluster?: string | null;
  request_id?: string | null;
  reporter?: string | null;
}

export interface TraceSpan {
  id: string;
  trace_id: string;
  span_id: string;
  parent_span_id: string | null;
  service: string;
  span_kind: "SERVER" | "CLIENT" | "INTERNAL";
  status_code: "OK" | "ERROR" | "UNSET";
  attributes: Record<string, unknown>;
}

export type AuthorType = "human" | "bot" | "unknown";

export interface ConfigRevision {
  id: string;
  repository: string;
  path: string;
  object_kind: string;
  object_name: string;
  field: string;
  previous_value: string;
  current_value: string;
  commit_sha: string;
  author: string;
  committed_at: ISODateTime;
  message: string;
  is_emergency: boolean;
  merged_at?: ISODateTime | null;
  synced_at?: ISODateTime | null;
  author_type: AuthorType;
}

export interface ChangeEvent {
  id: string;
  source: "git" | "gitops" | "k8s_audit" | "feature_flag";
  at: ISODateTime;
  summary: string;
  raw: Record<string, unknown>;
}

export interface ScenarioData {
  scenario_id: string;
  title: string;
  reading: string;
  window_start: ISODateTime;
  window_end: ISODateTime;
  rps: number;
  decision_time: ISODateTime;
  context: Record<string, unknown>;
  requests: RequestObservation[];
  metrics: MetricSeries[];
  logs: LogLine[];
  spans: TraceSpan[];
  revisions: ConfigRevision[];
  change_events: ChangeEvent[];
}

// ── Observe output ────────────────────────────────────────────
export interface ExclusionResult {
  rule_id: string;
  enabled: boolean;
  removed: number;
  sli_without_rule: number;
  explain: string;
}

export interface TierResult {
  tier: number;
  factor: number;
  long: string;
  short: string;
  fires: boolean;
}

export interface BurnResult {
  short_window: string;
  long_window: string;
  short_burn: number;
  long_burn_sustained: number;
  long_burn_clean_prior: number;
  long_burn_used: number;
  assumption: string;
  single_window_burn: number;
  tiers: TierResult[];
}

export interface RetryStats {
  upstream_rq_total: number;
  upstream_rq_retry: number;
  failed_attempt_rate: number;
  attempts_per_failed_request: number;
  load_amplification: number;
}

export interface ObserveResult {
  raw_total: number;
  raw_errors: number;
  raw_error_rate: number;
  exclusions: ExclusionResult[];
  user_visible_total: number;
  user_visible_errors: number;
  user_visible_error_rate: number;
  sli: number;
  objective: number;
  budget_total: number;
  budget_consumed: number;
  budget_consumed_pct: number;
  budget_remaining_pct: number;
  burn: BurnResult;
  metric_path_error_rate: number | null;
  path_mismatch_warning: string | null;
  canary_health: number | null;
  shed_rate: number | null;
  retry: RetryStats | null;
  is_burning: boolean;
}

// ── Attribute output ──────────────────────────────────────────
export type EvidenceKind = "metric" | "log" | "span" | "revision" | "change_event";

export interface EvidenceRef {
  kind: EvidenceKind;
  id: string;
  note: string;
}

export interface FieldChange {
  field: string;
  previous_value: string;
  current_value: string;
}

export interface Candidate {
  commit_sha: string | null;
  object_kind: string;
  object_name: string;
  fields: FieldChange[];
  mechanism_match: boolean;
  location_match: boolean;
  direction_match: boolean;
  minutes_before_decision: number | null;
  score_tuple: number[];
  ruled_out_reason: string | null;
}

export type Mechanism = "UO" | "UH" | "UT" | "URX" | "RL" | "UC" | "UPSTREAM_5XX" | "CANARY";

export interface Attribution {
  outcome: "attributed" | "ranked" | "abstained";
  mechanism: Mechanism | string | null;
  failing_edge: string | null;
  object_kind: string | null;
  object_name: string | null;
  fields: FieldChange[];
  change_event: string | null;
  author: string | null;
  author_type: string | null;
  change_age_minutes: number | null;
  evidence: EvidenceRef[];
  ruled_out: Candidate[];
  ranked: Candidate[];
  missing_evidence: string[];
  wording: "caused_by" | "correlated_with";
}

export type Severity = "SEV-1" | "SEV-2" | "SEV-3" | "UNATTRIBUTED";

export interface Impact {
  severity: Severity;
  severity_reason: string;
  blast_radius: string[];
  user_visible_requests: number;
  user_visible_error_rate: number;
  internal_error_rate: number | null;
  amplification: number | null;
}

// ── Decide / act ──────────────────────────────────────────────
export type LadderLevel =
  | "retry_with_backoff"
  | "refresh"
  | "circuit_break"
  | "fall_back"
  | "roll_back"
  | "quarantine"
  | "escalate";

export type AutonomyLevel = "L0" | "L1" | "L2" | "L3";

export interface PlannedAction {
  action_id: string;
  ladder_level: LadderLevel;
  action: string;
  target: string;
  field: string | null;
  to_value: string | null;
  idempotency_class: "idempotent" | "non_idempotent" | "irreversible";
  reversible: boolean;
  reversibility_note: string;
  blast_radius: string;
  autonomy_required: AutonomyLevel;
  requires_approval: boolean;
  idempotency_key: string;
}

export interface GuardResult {
  guard: string;
  verdict: "pass" | "refuse";
  reason: string;
  detail: Record<string, unknown>;
}

export type PlanStatus =
  | "proposed"
  | "awaiting_approval"
  | "approved"
  | "rejected"
  | "executed"
  | "escalated";

export interface RemediationPlan {
  plan_id: string;
  incident_id: string;
  actions: PlannedAction[];
  /** keyed by action_id */
  guard_results: Record<string, GuardResult[]>;
  status: PlanStatus;
  edited_by: string | null;
  edit_note: string | null;
}

export interface ActionRecord {
  action_id: string;
  plan_id: string;
  incident_id: string;
  idempotency_key: string;
  actor: string;
  executed_at: ISODateTime;
  before: Record<string, unknown>;
  after: Record<string, unknown>;
  outcome: "applied" | "refused" | "failed";
  simulated: boolean;
  /** present on a 200 replay (SCHEMA.md §4.3) */
  replayed?: boolean;
}

export interface Verification {
  cause_removed: boolean;
  symptom_resolved: boolean;
  post_action_burn: number;
  note: string;
  verified_at: ISODateTime;
}

// ── AI ────────────────────────────────────────────────────────
export interface ReasoningInput {
  incident_id: string;
  attribution: Attribution;
  candidates: Candidate[];
  evidence_texts: { id: string; kind: string; text: string }[];
  commits: {
    sha: string;
    author: string;
    author_type: string;
    age_minutes: number;
    message: string;
  }[];
  allowed_ladder_levels: string[];
}

export type IntentReading = "mistake" | "deliberate_mitigation" | "routine" | "unclear";

export interface ModelOutput {
  failure_mode_reading: { mode: string; evidence_ids: string[] };
  intent: { reading: IntentReading; cues: string[]; evidence_ids: string[] };
  /** ≤ 120 words, plain English */
  narrative: string;
  unknowns: string[];
  suggested_ladder_level: string;
  injection_suspected: boolean;
  injection_excerpt: string | null;
}

export interface GuardrailVerdict {
  layer: string;
  verdict: string;
  reason: string;
}

export interface TrajectoryStep {
  step: number;
  incident_id: string;
  at: ISODateTime;
  tool: string;
  args_digest: string;
  result_summary: string;
  guardrail: GuardrailVerdict[];
  duration_ms: number;
  tokens: number | null;
}

// ── Lifecycle (SCHEMA.md §2) ──────────────────────────────────
export type IncidentStatus =
  | "DETECTED"
  | "ATTRIBUTING"
  | "ATTRIBUTED"
  | "NEEDS_REVIEW"
  | "PLANNING"
  | "AWAITING_APPROVAL"
  | "EXECUTING"
  | "VERIFYING"
  | "RESOLVED"
  | "ESCALATED"
  | "NO_PAGE";

/** SCHEMA.md §2a, exact strings */
export type EventType =
  | "incident_detected"
  | "indicator_computed"
  | "cause_attributed"
  | "cause_declined"
  | "severity_changed"
  | "plan_proposed"
  | "approval_requested"
  | "action_executed"
  | "action_replayed"
  | "action_refused"
  | "recovery_verified"
  | "incident_resolved"
  | "incident_escalated"
  | "no_page_recorded"
  | "guardrail_rejected"
  | "injection_flagged"
  | "ai_unavailable"
  | "ai_analysis_recorded"
  | "correction_recorded"
  | "autonomy_changed"
  | "kill_switch_changed"
  | "closure_refused"
  | "verification_failed"
  | "incident_reopened"
  /** [CONTRACT] P3: a human approved, rejected or escalated a plan or action */
  | "approval_recorded";

export interface HistoryEvent {
  id?: number;
  entity_id?: string;
  incident_id?: string | null;
  event_type: EventType | string;
  /** 'pipeline' | 'agent' | 'role:sre:<name>' ... */
  actor: string;
  at: ISODateTime;
  note: string | null;
  before_json?: string | null;
  after_json?: string | null;
  /** P3 API also sends the parsed objects */
  before?: Record<string, unknown> | null;
  after?: Record<string, unknown> | null;
}

// ── API shapes (SCHEMA.md §4) ─────────────────────────────────
export type Role = "sre" | "platform" | "service_owner" | "manager";
export type Reading = "original" | "corrected";

export interface Health {
  api: "ok";
  db: "ok" | "down";
  ai: { adapter: string; available: boolean };
  mode: "normal" | "degraded";
}

// ── GET /config (SCHEMA.md §4.1, §5): slo.yaml + agent.yaml as the API holds them now ──
export type ReasoningAdapter = "rules" | "llm" | "fault";
export type LongWindowAssumption = "sustained" | "clean_prior";

export interface ExclusionRule {
  id: string;
  enabled: boolean;
  match: Record<string, unknown>;
}

export interface SloConfig {
  reading: Reading;
  long_window_assumption: LongWindowAssumption;
  rps: number;
  services: Record<string, { name: string; edge_path: boolean; measured_at: string; objective: number; window_days: number }>;
  exclusions: ExclusionRule[];
  burn_rate_ladder: { tier: number; long: string; short: string; factor: number; action: string }[];
  safety: { human_change_hold_minutes: number; emergency_pattern: string; bot_authors_pattern: string };
  timezone: { store: string; display: string };
}

export interface AgentConfig {
  reasoning: { adapter: ReasoningAdapter; llm?: Record<string, unknown> };
  autonomy: { default: AutonomyLevel; per_action: Record<string, AutonomyLevel>; kill_switch: boolean };
  budgets?: Record<string, number>;
  max_retries?: number;
  /** live value: POST /agent/kill-switch changes it without touching agent.yaml */
  kill_switch: boolean;
}

export interface ConfigView {
  slo: SloConfig;
  agent: AgentConfig;
  /** A's P4: which fixtures new runs use; seed null = the organiser's fixtures as shipped */
  fixtures?: { dir: string; seed: number | null };
}

/** PUT /config body: partial, only these keys (SCHEMA.md §4.1) */
export interface ConfigPatch {
  objective?: number;
  reading?: Reading;
  long_window_assumption?: LongWindowAssumption;
  exclusions?: { id: string; enabled: boolean }[];
  reasoning_adapter?: ReasoningAdapter;
  autonomy?: AutonomyLevel;
  kill_switch?: boolean;
}

/** PUT /config reply: the new config plus every incident's recomputed burn */
export interface ConfigUpdate {
  config: ConfigView;
  recompute: { incident_id: string; burn: number; sli: number; is_burning: boolean }[];
}

export interface ScenarioSummary {
  id: string;
  title: string;
  reading_available: Reading[];
}

export interface AIBlock {
  adapter: string;
  available: boolean;
  output: ModelOutput | null;
  /** fault: which scripted fault produced it (scenario R, A's P4) */
  rejections: { layer: string; reason: string; fault?: string | null }[];
}

export interface Injection {
  source: string;
  excerpt: string;
}

export interface Budget {
  consumed: number;
  consumed_pct: number;
  remaining_pct: number;
}

/** SCHEMA.md §4.2: the shape the UI builds against. */
export interface IncidentDetail {
  id: string;
  scenario_id: string;
  reading: Reading | string;
  status: IncidentStatus;
  severity: Severity | null;
  severity_reason: string | null;
  autonomy_level: AutonomyLevel;
  manual_review: boolean;
  decision_time: ISODateTime;
  observe: ObserveResult | null;
  attribution: Attribution | null;
  impact: Impact | null;
  ai: AIBlock | null;
  injections: Injection[];
  plan: RemediationPlan | null;
  actions: ActionRecord[];
  verification: Verification | null;
  budget: Budget | null;
  history: HistoryEvent[];
}

/** GET /incidents list item, as A's P3 API sends it. */
export interface IncidentSummary {
  id: string;
  scenario_id: string;
  reading?: Reading | string;
  manual_review?: boolean;
  status: IncidentStatus;
  severity: Severity | null;
  service?: string;
  failing_edge?: string | null;
  burn?: number | null;
  /** incidents.budget_consumed_pct (SCHEMA.md §3) */
  budget_consumed_pct?: number | null;
  created_at?: ISODateTime;
  updated_at?: ISODateTime;
}

// ── Errors (SCHEMA.md §4.3) ───────────────────────────────────
export type ApiErrorCode =
  | "VALIDATION_ERROR"
  | "NOT_FOUND"
  | "FORBIDDEN"
  | "APPROVAL_MISSING"
  | "INVALID_TRANSITION"
  | "RECENT_HUMAN_CHANGE"
  | "CONTROLLER_CONFLICT"
  | "NO_VERIFICATION"
  | "SOURCE_UNAVAILABLE"
  /** [CONTRACT] P3, 409: a blocking guard other than self-heal refused (e.g. target_value_sanity) */
  | "GUARD_REFUSED";

export interface ApiErrorBody {
  error: ApiErrorCode | string;
  message: string;
  detail: Record<string, unknown>;
}

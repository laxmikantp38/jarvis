export interface LiveEvent {
  id: number;
  at: string;
  type: string;
  member: string;
  job_id: string;
  project: string;
  data: Record<string, unknown>;
}

export interface ProjectRef {
  key: string;
  name: string;
}

export interface JobCard {
  id: string;
  member: string;
  member_name: string;
  title: string;
  status: string;
  project: string;
  result: string;
  finished_at: string | null;
}

export interface MemberCard {
  key: string;
  name: string;
  title: string;
  colour: string;
  initials: string;
  state: string;
  doing: string;
  job: string;
  today: number;
}

export interface ProjectSummary extends ProjectRef {
  open: number;
  in_progress: number;
  completed: number;
  recent: LiveEvent[];
}

export interface TriggerCard {
  key: string;
  title: string;
  when: string;
  next: string;
}

export interface Overview {
  name: string;
  /** From company.toml; empty when the file has no name. */
  company?: { name: string; tagline: string; logo?: string };
  /** The kind of computer this copy runs on: each has an office of its own. */
  system?: string;
  owner: string;
  now: string;
  zone: string;
  online: boolean;
  /** True while the owner has paused the whole system (Settings > System, or /pause). */
  paused?: boolean;
  project: string;
  projects: ProjectRef[];
  kpis: {
    active: number;
    in_progress: number;
    completed_today: number;
    approvals: number;
    employees_online: number;
    employees_working: number;
  };
  project_cards: ProjectSummary[];
  team: MemberCard[];
  completed: JobCard[];
  events: LiveEvent[];
  last_event_id: number;
  usage: { calls: number; tokens: number; cost_usd: number };
  triggers: TriggerCard[];
  machine: { cpu: number; memory: number; disk: number; uptime_hours: number };
}

export interface TalkLine {
  /** The stored message's id; absent on live lines that are not stored yet. */
  id?: number;
  /** `text` (or absent), `approval` (a card) or `suggestions` (chips). */
  kind?: string;
  payload?: Record<string, unknown> | null;
  at: string;
  /** The day of a stored message ("30 Nov"); absent on live lines. */
  day?: string;
  speaker: string;
  text: string;
  /** A short human version of a job's result, shown first; the full `text` sits behind "Details". */
  brief?: string;
  job: string;
}

export interface ApprovalJob {
  id: string;
  title: string;
  member: string;
  member_name: string;
  project: string;
}

export interface PendingApproval {
  id: string;
  tool: string;
  action: string;
  target: string;
  consequences: string;
  level: number;
  requested_at: string;
  expires_at: string;
  left_minutes: number;
  job: ApprovalJob | null;
  project: string;
}

export interface DecidedApproval {
  id: string;
  tool: string;
  action: string;
  target: string;
  level: number;
  outcome: string;
  requested_at: string;
  decided_at: string;
  decided_by: string;
}

export interface Approvals {
  pending: PendingApproval[];
  history: DecidedApproval[];
}

export interface AiProvider {
  id: string;
  name: string;
  kind: string;
  base_url: string;
  secret_name: string;
  enabled: boolean;
  talks: boolean;
  /** Never the key itself: stored here, supplied by an environment variable, or missing. */
  key: "stored" | "env" | "missing";
  env_var: string;
}

export interface AiModel {
  ref: string;
  provider: string;
  model_id: string;
  label: string;
  capabilities: string[];
  price_in: number | null;
  price_out: number | null;
  enabled: boolean;
  timeout_s: number | null;
  context_tokens: number | null;
  pricing: "free" | "priced" | "unpriced";
  free: boolean;
  chats: boolean;
  no_thinking: boolean;
  /** The provider answered 404 or 410 for it. */
  retired?: boolean;
  /** Offered only while a retired model is still on a list. */
  replacement?: { ref: string; label: string } | null;
  /** The last model test; null when it was never run. */
  verified: AiVerified | null;
}

export interface AiVerified {
  chat: boolean;
  tools: boolean;
  /** null when the model is not marked as seeing images. */
  vision: boolean | null;
  latency_ms: number;
  checked_at: string;
  errors?: Record<string, string>;
}

/** One model put first on an employee's list until `expires_at`. */
export interface AiOverride {
  member: string;
  model: string;
  expires_at: string;
  set_at: string;
}

/** A model list as it was before a change. */
export interface AiHistoryEntry {
  id: number;
  member: string;
  models: string[];
  changed_at: string;
  source: string;
}

export interface AiEmployee {
  key: string;
  name: string;
  title: string;
  models: string[];
  usable: boolean;
  /** Present for employees only: the temporary first model, when one is running. */
  override?: AiOverride | null;
}

export interface AiRegistry {
  kinds: string[];
  capabilities: string[];
  limits: { max_models: number; timeout_min: number; timeout_max: number; timeout_default: number };
  providers: AiProvider[];
  models: AiModel[];
  suggestions: Record<string, string[]>;
  employees: AiEmployee[];
  /** The `default` and `task:vision` lists, which belong to no employee. */
  shared_lists: AiEmployee[];
}

export interface UsageLine {
  key: string;
  name: string;
  calls: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
}

export interface AiAttempt {
  at: string;
  member: string;
  member_name: string;
  model: string;
  outcome: string;
  latency_ms: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  priced: boolean;
  fallback_from: string;
  error: string;
}

export interface ModelHealth {
  provider: string;
  model: string;
  label: string;
  enabled: boolean;
  timeout_s: number;
  listed: boolean | null;
  last_outcome: string;
  last_at: string;
  last_ok_at: string;
  failures_last_hour: number;
}

export interface AiUsage {
  totals: { calls: number; tokens: number; cost_usd: number };
  by_member: UsageLine[];
  by_model: UsageLine[];
  recent: AiAttempt[];
  health: ModelHealth[];
  /** Month to date per scope; null when budgets are not set up. */
  month?: MonthSpend | null;
}

export type BudgetScope = "global" | "provider" | "model" | "member" | "workspace";

export interface SpendLine { key: string; spent_usd: number; eval_usd: number }

export interface MonthSpend {
  month: string;
  spent_usd: number;
  eval_usd: number;
  by_provider: SpendLine[];
  by_model: SpendLine[];
  by_member: SpendLine[];
  by_workspace: SpendLine[];
}

export interface BudgetLine {
  id: number;
  scope: BudgetScope;
  key: string;
  name: string;
  limit_usd: number;
  alert_pct: number;
  spent_usd: number;
  eval_usd: number;
  pct: number;
  state: "ok" | "alert" | "reached";
}

export interface BudgetChoice { key: string; name: string; pricing?: string }

export interface AiBudgets {
  available: boolean;
  free_only: boolean;
  month?: string;
  budgets: BudgetLine[];
  spend?: MonthSpend;
  choices: Partial<Record<BudgetScope, BudgetChoice[]>>;
}

export interface ActionRecord {
  id: string;
  at: string;
  tool: string;
  level: number;
  result: string;
  detail: string;
  authorised_by: string;
}

export interface ToolSpec {
  name: string;
  capability: string;
  side_effects: string;
  level: number;
  level_name: string;
  needs_approval: boolean;
  enabled: boolean;
}

/** One window of a member's ratings: how many replies were rated, how many poor, and the poor rate (%). */
export interface FeedbackWindow {
  rated: number;
  poor: number;
  poor_rate: number | null;
}

/** The owner's ratings of one member's replies, from `/api/feedback/stats`. */
export interface FeedbackMember {
  member: string;
  name: string;
  days_7: FeedbackWindow;
  days_30: FeedbackWindow;
  reasons: string[];
}

/** One provider's last hour, from /api/ai/provider-health. */
export interface ProviderHealthRow {
  id: string;
  name: string;
  enabled: boolean;
  usable: { ref: string; label: string }[];
  ok: number;
  failed: number;
  avg_latency_ms: number | null;
  /** Models the breaker is skipping, and until when (ISO). */
  cooling: { ref: string; label: string; until: string }[];
  /** "no key", "key rejected", "no credits", or empty. */
  problem: string;
  last_error: string;
}

/** A saved evaluation run, as /api/eval/runs lists it. */
export interface EvalRunSummary {
  label: string;
  file: string;
  model: string;
  started_at: string;
  partial: boolean;
  cases: number;
  pass_rate: number;
}

/** The numbers for one run over a group of cases. */
export interface BenchStats {
  cases: number;
  passed: number;
  pass_rate: number;
  avg_latency_s: number;
  input_tokens: number;
  output_tokens: number;
  tokens: number;
  cost_usd: number | null;
  /** "$0.0012", "free" or "unpriced". */
  cost: string;
  tool_cases: number;
  tool_ok: number;
  tool_rate: number | null;
  errors: number;
  fallbacks: number;
}

/** /api/eval/compare: the runs in the order asked, overall and per category (null: no cases). */
export interface EvalCompare {
  runs: { label: string; model: string; started_at: string; partial: boolean; allow_fallback: boolean }[];
  overall: (BenchStats | null)[];
  by_category: Record<string, (BenchStats | null)[]>;
}

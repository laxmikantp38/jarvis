/** The activity log's shapes, as /api/activity and /api/activity/job/{id} send them. */

export interface ActivityCommand {
  at: string;
  text: string;
  channel: string;
  workspace: string;
}

export interface Lifecycle {
  job_id: string;
  title: string;
  /** ok, failed, cancelled, waiting or running. */
  status: string;
  project: string;
  created_at: string;
  finished_at: string;
  duration_ms: number | null;
  command: ActivityCommand | null;
  members: string[];
  models: string[];
  jobs: number;
  model_calls: number;
  failed_calls: number;
  tool_runs: number;
}

export interface ActivityOptions {
  members: { key: string; name: string }[];
  modules: string[];
  statuses: string[];
  providers: { id: string; name: string }[];
}

export interface ActivityPage {
  lifecycles: Lifecycle[];
  next: string;
  names: Record<string, string>;
  options: ActivityOptions;
}

interface ItemBase {
  at: string;
  member?: string;
}

export type ActivityItem =
  | (ItemBase & { kind: "tool"; tool: string; result: string; duration_ms: number; summary: string; partial: boolean; from_steps?: boolean })
  | (ItemBase & { kind: "model"; provider: string; model: string; status: string; outcome: string; latency_ms: number; tokens: number; cost_usd: number; fallback_from: string; error: string })
  | (ItemBase & { kind: "qa"; verdict: string; summary: string })
  | (ItemBase & { kind: "approval"; state: string; tool: string; target: string; approval_id: string })
  | (ItemBase & { kind: "status"; state: string; text: string })
  | (ItemBase & { kind: "event"; type: string; text: string })
  | (ItemBase & { kind: "job"; job: ActivityJob });

export interface ActivityJob {
  job_id: string;
  member: string;
  title: string;
  status: string;
  state: string;
  level: number;
  project: string;
  created_at: string;
  started_at: string;
  finished_at: string;
  duration_ms: number | null;
  result: string;
  items: ActivityItem[];
}

export interface ActivityDetail {
  lifecycle: Lifecycle;
  command: ActivityCommand | null;
  tree: ActivityJob;
  outcome: { status: string; result: string };
  names: Record<string, string>;
}

export interface ActivityFilters {
  q: string;
  member: string;
  project: string;
  module: string;
  provider: string;
  status: string;
  since: string;
}

export const NO_FILTERS: ActivityFilters = { q: "", member: "", project: "", module: "", provider: "", status: "", since: "" };

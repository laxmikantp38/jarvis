import type { LiveEvent } from "./types";

/** What the Task Manager, Team, Notifications and Settings endpoints return. */

export interface BoardJob {
  id: string;
  title: string;
  brief: string;
  status: string;
  open: boolean;
  member: string;
  member_name: string;
  initials: string;
  colour: string;
  project: string;
  project_name: string;
  priority: string;
  deadline: string;
  overdue: boolean;
  steps: number;
  step_budget: number;
  attempt: number;
  retry_of: string;
  parent: string;
  /** The member who handed this job over (Kabir to Meera); empty when the owner asked. */
  requested_by?: string;
  requested_by_name?: string;
  depends_on: string[];
  expected_output: string;
  created_at: string;
  started_at: string;
  finished_at: string;
  result: string;
  /** "verified", "failed_qa", "unchecked" or empty when no check ran. */
  verification?: string;
  verification_note?: string;
  /** For a QA check the team started itself: the job it checks. */
  qa_for?: string;
}

export interface BoardMember {
  key: string;
  name: string;
  title: string;
  initials: string;
  colour: string;
  workspaces: string[];
}

export interface Board {
  project: string;
  projects: { key: string; name: string }[];
  members: BoardMember[];
  jobs: BoardJob[];
  finished_total: number;
  finished_shown: number;
  now: string;
  zone: string;
}

export interface TaskDetail extends BoardJob {
  log: { at: string; kind: string; detail: string }[];
  dependencies: { id: string; title: string; status: string }[];
  attempts: { id: string; attempt: number; status: string; at: string; current: boolean }[];
  approvals: { id: string; action: string; target: string; level: number; outcome: string; requested_at: string }[];
  tokens: number;
  files: string[];
}

export interface OwnerTask {
  id: string;
  title: string;
  project: string;
  project_name: string;
  attention: string;
  notes: string;
  created_at: string;
}

export interface OwnerTasks {
  project: string;
  tasks: OwnerTask[];
  projects: { key: string; name: string }[];
}

export interface TeamCardData {
  key: string;
  name: string;
  title: string;
  colour: string;
  initials: string;
  photo: string;
  state: string;
  doing: string;
  /** False while the owner has switched this employee off: no new work reaches them. */
  enabled?: boolean;
  disabled_reason?: string;
  workspaces: { key: string; name: string }[];
  current: BoardJob | null;
  done: number;
  failed: number;
  open: number;
  success_rate: number | null;
  tokens_today: number;
  cost_today: number;
}

export interface TeamData {
  online: boolean;
  members: TeamCardData[];
}

export interface Employee extends TeamCardData {
  brief: string;
  tools: string[];
  models: { ref: string; provider: string; model: string }[];
  history: BoardJob[];
  log: LiveEvent[];
  stopped: string[];
}

export interface FeedItem extends LiveEvent {
  categories: string[];
  workspace: string;
  member_name: string;
}

export interface Feed {
  items: FeedItem[];
  last_id: number;
  categories: string[];
  policy: { daily_budget: number; quiet_hours: string; blackouts: string[]; keys: Record<string, string> };
  today: { delivered: number; held: number; batched: number; duplicates: number; failed: number; still_held: number };
  zone: string;
}

export interface SettingRow {
  label: string;
  value: string | number | boolean | null;
  key: string;
  how: string;
}

export interface SettingsSummary {
  general: SettingRow[];
  integrations: {
    telegram: { connected: boolean; why: string; keys: string[]; how: string };
    channels: { name: string; reach: string; order: string }[];
    social: {
      workspace: string;
      workspace_name: string;
      platform: string;
      handle: string;
      connected: boolean;
      credential: string;
    }[];
  };
  notifications: SettingRow[];
  security: SettingRow[];
  ai: SettingRow[];
  appearance: SettingRow[];
  system: {
    rows: SettingRow[];
    backups: { name: string; bytes: number; at: string }[];
    backup_folder: string;
  };
}

export interface TodayPlan {
  date: string;
  now: { title: string; project: string; reason: string; band: string; score: number | null; window_minutes: number };
  plan: { start: string; title: string; band: string; minutes: number }[];
  not_today: { title: string; why: string }[];
  capacity: { available: number; planned: number; held_back: number };
  worth_dropping: { title: string; why: string; suggestion: string }[];
  ranking: { title: string; project: string; band: string; score: number; why: string }[];
}

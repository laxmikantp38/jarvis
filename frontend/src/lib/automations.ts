/** Automations: the documents the server sends and the form's own shape. */
import type { ScheduleType } from "./alarms";

export type NotifyId = "finish" | "failure" | "never";

export interface AutomationRun {
  id: number;
  fired_at: string;
  fired_local: string;
  due_local: string;
  trigger: "schedule" | "manual" | "catch_up";
  job_id: string;
  outcome: string;
  outcome_label: string;
  ok: boolean;
  error: string;
  finished_local: string;
}

export interface AutomationView {
  id: string;
  name: string;
  member: string;
  member_name: string;
  workspace: string;
  instructions: string;
  trigger: string;
  schedule: { type: ScheduleType; time: string; date: string; days: number[]; month_day: number | null };
  describe: string;
  enabled: boolean;
  notify: NotifyId;
  catch_up: boolean;
  catch_up_pending: boolean;
  seeded: boolean;
  tools: string[];
  status: "paused" | "running" | "scheduled" | "done";
  next_due_at: string;
  next_local: string;
  last_run: AutomationRun | null;
}

export interface AutomationsDoc {
  available: boolean;
  zone?: string;
  now?: string;
  automations: AutomationView[];
  members?: { key: string; name: string; title: string; workspaces: string[] }[];
  workspaces?: { key: string; name: string }[];
  notify?: NotifyId[];
}

export interface AutomationHistory {
  id: string;
  runs: AutomationRun[];
}

export interface AutomationDraft {
  name: string;
  member: string;
  workspace: string;
  instructions: string;
  schedule: ScheduleType;
  time: string;
  date: string;
  days: number[];
  month_day: string;
  notify: NotifyId;
  catch_up: boolean;
  enabled: boolean;
}

export const NOTIFY_LABEL: Record<NotifyId, string> = {
  finish: "Every result",
  failure: "Only when it fails",
  never: "Never",
};

export const TRIGGER_LABEL: Record<string, string> = {
  schedule: "on schedule",
  manual: "run now",
  catch_up: "catch-up",
};

export function emptyAutomation(): AutomationDraft {
  return {
    name: "", member: "chief", workspace: "", instructions: "", schedule: "weekly", time: "10:00",
    date: "", days: [0], month_day: "1", notify: "finish", catch_up: false, enabled: true,
  };
}

export function automationDraftOf(a: AutomationView): AutomationDraft {
  return {
    name: a.name,
    member: a.member,
    workspace: a.workspace,
    instructions: a.instructions,
    schedule: a.schedule.type,
    time: a.schedule.time,
    date: a.schedule.date,
    days: a.schedule.days.length ? a.schedule.days : [0],
    month_day: String(a.schedule.month_day ?? 1),
    notify: a.notify,
    catch_up: a.catch_up,
    enabled: a.enabled,
  };
}

/** The draft as the server's form: only the fields its schedule type reads. */
export function automationPayload(d: AutomationDraft): Record<string, unknown> {
  const base: Record<string, unknown> = {
    name: d.name.trim(), member: d.member, workspace: d.workspace, instructions: d.instructions.trim(),
    schedule: d.schedule, time: d.time, notify: d.notify, catch_up: d.catch_up, enabled: d.enabled,
  };
  if (d.schedule === "once") return { ...base, date: d.date };
  if (d.schedule === "weekly") return { ...base, days: d.days };
  if (d.schedule === "monthly") return { ...base, month_day: Number(d.month_day) };
  return base;
}

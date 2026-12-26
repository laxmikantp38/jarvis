import type { BoardJob, BoardMember } from "./workTypes";

export interface Lane {
  id: string;
  title: string;
  statuses: string[];
}

/** The board's five columns, in the design's order. Work that stopped has its own lane below them. */
export const LANES: Lane[] = [
  { id: "backlog", title: "Backlog", statuses: ["created"] },
  { id: "todo", title: "To Do", statuses: ["assigned"] },
  { id: "progress", title: "In Progress", statuses: ["in_progress", "planning", "awaiting_service"] },
  { id: "review", title: "Under Review", statuses: ["under_review", "waiting_approval", "waiting_input"] },
  { id: "done", title: "Completed", statuses: ["completed", "verified"] },
];
export const HELD_STATUSES = ["paused", "failed", "cancelled"];

export const STATUS_WORD: Record<string, string> = {
  created: "Backlog",
  assigned: "To do",
  planning: "Planning",
  in_progress: "In progress",
  waiting_input: "Needs input",
  waiting_approval: "Needs approval",
  under_review: "Under review",
  awaiting_service: "Awaiting external service",
  completed: "Completed",
  verified: "Verified",
  failed: "Failed",
  cancelled: "Cancelled",
  paused: "Paused",
  missing: "Missing",
};

export const STATUS_TONE: Record<string, string> = {
  created: "dim", assigned: "cyan", planning: "violet", in_progress: "violet",
  waiting_input: "warn", waiting_approval: "warn", under_review: "warn", awaiting_service: "warn",
  completed: "ok", verified: "ok", failed: "bad", cancelled: "dim", paused: "warn", missing: "bad",
};

export const PRIORITY_TONE: Record<string, string> = { urgent: "bad", high: "warn", normal: "cyan", low: "dim" };

export interface Grouped {
  lanes: { lane: Lane; jobs: BoardJob[] }[];
  held: { status: string; jobs: BoardJob[] }[];
  heldCount: number;
}

const RANK: Record<string, number> = { urgent: 0, high: 1, normal: 2, low: 3 };

/** Urgent first, then the nearest deadline, then the oldest. */
export function byUrgency(a: BoardJob, b: BoardJob): number {
  const rank = (RANK[a.priority] ?? 2) - (RANK[b.priority] ?? 2);
  if (rank) return rank;
  const due = (a.deadline || "9").localeCompare(b.deadline || "9");
  return due || a.created_at.localeCompare(b.created_at);
}

function newestFirst(a: BoardJob, b: BoardJob): number {
  return (b.finished_at || b.created_at).localeCompare(a.finished_at || a.created_at);
}

export function groupBoard(jobs: BoardJob[]): Grouped {
  const lanes = LANES.map((lane) => ({
    lane,
    jobs: jobs.filter((j) => lane.statuses.includes(j.status)).sort(lane.id === "done" ? newestFirst : byUrgency),
  }));
  const held = HELD_STATUSES.map((status) => ({
    status,
    jobs: jobs.filter((j) => j.status === status).sort(byUrgency),
  }));
  return { lanes, held, heldCount: held.reduce((n, h) => n + h.jobs.length, 0) };
}

/** Steps taken out of the step budget; completed work is whole, unstarted work is empty. */
export function progressOf(job: BoardJob): number {
  if (job.status === "completed" || job.status === "verified") return 100;
  if (!job.steps || !job.step_budget) return 0;
  return Math.min(95, Math.round((job.steps / job.step_budget) * 100));
}

// One implementation each, shared with the workspace pages.
export { colourOf as workspaceColour, verbsFor } from "./workspaces";

/** Statuses a job can be moved to another employee from: queued, paused or failed, never running. */
export const REASSIGNABLE = new Set(["created", "assigned", "paused", "failed"]);
export const canReassign = (job: { status: string }): boolean => REASSIGNABLE.has(job.status);

/** What the QA check said, as a short word for a card, or "" when none ran. */
export function verificationWord(job: { verification?: string }): string {
  return { verified: "QA passed", failed_qa: "QA failed", unchecked: "Not QA-checked" }[job.verification ?? ""] ?? "";
}
export type { Verb } from "./workspaces";

export interface Load {
  member: BoardMember;
  counts: Record<string, number>;
  open: number;
  overdue: number;
  urgent: number;
}

/** Open work per employee, split by lane, for the Workload tab. */
export function workloadOf(jobs: BoardJob[], members: BoardMember[]): Load[] {
  return members.map((member) => {
    const mine = jobs.filter((j) => j.member === member.key && j.open);
    const counts: Record<string, number> = {};
    for (const lane of LANES) counts[lane.id] = mine.filter((j) => lane.statuses.includes(j.status)).length;
    counts.paused = mine.filter((j) => j.status === "paused").length;
    return {
      member,
      counts,
      open: mine.length,
      overdue: mine.filter((j) => j.overdue).length,
      urgent: mine.filter((j) => j.priority === "urgent" || j.priority === "high").length,
    };
  });
}

export interface Bar {
  job: BoardJob;
  left: number;
  width: number;
  due: number | null;
}

/** Each job as a bar on one shared axis, from its start to its end (or now), with its deadline marked. */
export function timelineOf(jobs: BoardJob[], now: string): { bars: Bar[]; from: number; to: number } {
  const time = (iso: string) => Date.parse(iso);
  const clock = time(now);
  const rows = jobs.filter((j) => Number.isFinite(time(j.started_at || j.created_at)));
  if (!rows.length || !Number.isFinite(clock)) return { bars: [], from: clock, to: clock };
  const starts = rows.map((j) => time(j.started_at || j.created_at));
  const ends = rows.flatMap((j) => [time(j.finished_at || now), j.deadline ? time(j.deadline) : clock]);
  const deadlines = rows.flatMap((j) => (j.deadline ? [time(j.deadline)] : []));
  const from = Math.min(...starts, ...deadlines);
  const to = Math.max(...ends, clock, from + 3_600_000);
  const pct = (t: number) => ((t - from) / (to - from)) * 100;
  const bars = rows.map((job) => {
    const start = time(job.started_at || job.created_at);
    const end = Math.max(time(job.finished_at || now), start);
    return {
      job,
      left: pct(start),
      width: Math.max(1.5, pct(end) - pct(start)),
      due: job.deadline ? pct(time(job.deadline)) : null,
    };
  });
  return { bars: bars.sort((a, b) => a.left - b.left), from, to };
}

/** What a card says about its deadline. */
export function dueText(job: Pick<BoardJob, "deadline" | "overdue">, format: (iso: string) => string): string {
  if (!job.deadline) return "";
  return `${job.overdue ? "Overdue" : "Due"} ${format(job.deadline)}`;
}

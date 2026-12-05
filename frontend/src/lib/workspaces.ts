import type { CalendarItem, Division, SocialWorkspace } from "./workspaceTypes";

export type View = "month" | "week" | "day";

/** The workspaces' own colours: one map for every page, so a badge means the same everywhere. */
export const WORKSPACE_COLOURS: Record<string, string> = {
  ghumr: "#00BFFF",
  bazaar: "#FFB547",
  railzy: "#20D98A",
  etu: "#895CFF",
};
const NO_WORKSPACE = "#94A8BA";
const PALETTE = ["#00BFFF", "#20D98A", "#895CFF", "#FFB547", "#FF4D5E", "#7fdcff"];

/** A workspace's colour; another project gets a steady colour of its own, none gets grey. */
export function colourOf(key: string): string {
  if (!key) return NO_WORKSPACE;
  if (WORKSPACE_COLOURS[key]) return WORKSPACE_COLOURS[key];
  let sum = 0;
  for (const ch of key) sum += ch.charCodeAt(0);
  return PALETTE[sum % PALETTE.length];
}

const CHANGES = new Set([
  "task.created", "task.assigned", "task.completed", "task.failed", "task.paused", "task.resumed",
  "task.cancelled", "task.retried", "approval.requested", "approval.approved", "approval.rejected",
]);

/**
 * The id of the newest event that changes what these pages show (work, approvals, and any
 * `extra` types), else null. Progress ticks and agent chatter never refetch a page.
 */
export function changeCue(event: { id: number; type: string } | null | undefined, extra: string[] = []): number | null {
  return event && (CHANGES.has(event.type) || extra.includes(event.type)) ? event.id : null;
}

/** What the selector offers once the server has said which workspaces exist. */
export function selectorOptions(
  listed: { key: string; name: string }[] | undefined,
  fallback: { key: string; name: string }[] | undefined,
): { key: string; name: string }[] {
  return listed && listed.length ? listed : (fallback ?? []);
}

/** Items of one workspace, or all of them. An item with no workspace is only in "all". */
export function itemsFor(items: CalendarItem[], selected: string): CalendarItem[] {
  return selected === "all" ? items : items.filter((i) => i.workspace === selected);
}

/** The business workspaces only: Business Social Media never shows a personal one. */
export function businessOnly<T extends { division?: Division | string }>(spaces: T[]): T[] {
  return spaces.filter((s) => s.division === "business");
}

/** What Business Social Media shows for the selector: the chosen business workspace, else all of them. */
export function socialScope(spaces: SocialWorkspace[], selected: string): SocialWorkspace[] {
  const business = businessOnly(spaces);
  const one = business.filter((s) => s.key === selected);
  return one.length ? one : business;
}

/** Whether the selector currently names a workspace Business Social Media must not show. */
export function isPersonalSelection(spaces: { key: string; division?: Division | string }[], selected: string): boolean {
  return spaces.some((s) => s.key === selected && s.division === "personal");
}

export type Verb = "pause" | "resume" | "cancel" | "retry";

/** The controls a job offers in its state, matching the job engine: a job waiting on approval can only be cancelled. */
export function verbsFor(job: { status: string; open: boolean }): Verb[] {
  if (job.status === "paused") return ["resume", "cancel"];
  if (job.status === "failed" || job.status === "cancelled") return ["retry"];
  if (!job.open) return [];
  if (job.status === "waiting_approval") return ["cancel"];
  return ["pause", "cancel"];
}

// --- calendar dates: plain yyyy-mm-dd strings, so no zone arithmetic can shift a day -------------

const pad = (n: number) => String(n).padStart(2, "0");
export const isoDay = (d: Date): string => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

export function parseDay(day: string): Date {
  const [y, m, d] = day.split("-").map(Number);
  return new Date(y, (m || 1) - 1, d || 1);
}

export const addDays = (day: string, n: number): string => {
  const d = parseDay(day);
  d.setDate(d.getDate() + n);
  return isoDay(d);
};

const mondayOf = (day: string): string => {
  const d = parseDay(day);
  return addDays(day, -((d.getDay() + 6) % 7));
};

/** The dates a view asks the server for: a month grid runs from a Monday to a Sunday. */
export function rangeFor(view: View, anchor: string): { from: string; to: string } {
  if (view === "day") return { from: anchor, to: anchor };
  if (view === "week") {
    const from = mondayOf(anchor);
    return { from, to: addDays(from, 6) };
  }
  const first = parseDay(anchor);
  first.setDate(1);
  const last = new Date(first.getFullYear(), first.getMonth() + 1, 0);
  return { from: mondayOf(isoDay(first)), to: addDays(mondayOf(isoDay(last)), 6) };
}

export function daysIn(from: string, to: string): string[] {
  const out: string[] = [];
  for (let day = from; day <= to; day = addDays(day, 1)) out.push(day);
  return out;
}

/** Move the anchor one step: a month, a week or a day. */
export function step(view: View, anchor: string, direction: 1 | -1): string {
  if (view === "day") return addDays(anchor, direction);
  if (view === "week") return addDays(anchor, 7 * direction);
  const d = parseDay(anchor);
  return isoDay(new Date(d.getFullYear(), d.getMonth() + direction, 1));
}

export function byDay(items: CalendarItem[]): Map<string, CalendarItem[]> {
  const out = new Map<string, CalendarItem[]>();
  for (const item of items) out.set(item.day, [...(out.get(item.day) ?? []), item]);
  return out;
}

/** A daily or weekday routine with no workspace (Morning, Gym): it would fill every day, so the calendar hides it by default. */
export function isRoutine(item: CalendarItem): boolean {
  return item.kind === "trigger" && !item.workspace && /^(every day|weekdays)(\s|$)/i.test(item.detail);
}

export const KIND_LABEL: Record<string, string> = {
  post: "Business post",
  reel: "Vlog / reel",
  deadline: "Deadline",
  trigger: "Scheduled",
};

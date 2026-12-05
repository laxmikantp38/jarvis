import type { LiveEvent } from "./types";

export const ALL = "all";
const STORE = "ui.project";

/** An event belongs to a project selection when "all" is chosen or it carries that project. */
export function inProject(event: { project: string }, selected: string): boolean {
  return selected === ALL || event.project === selected;
}

export function filterByProject<T extends { project: string }>(items: T[], selected: string): T[] {
  return items.filter((item) => inProject(item, selected));
}

const SAME_MOMENT_MS = 2000;

/**
 * One line per job outcome: an `agent.*` event is dropped when a `task.*` event for the
 * same job happened at the same moment (a finished job otherwise shows up twice).
 */
export function dedupeOutcomes(events: LiveEvent[]): LiveEvent[] {
  const tasks = events.filter((e) => e.type.startsWith("task.") && e.job_id);
  return events.filter(
    (e) =>
      !(
        e.type.startsWith("agent.") &&
        e.job_id &&
        tasks.some(
          (t) => t.job_id === e.job_id && Math.abs(Date.parse(t.at) - Date.parse(e.at)) < SAME_MOMENT_MS,
        )
      ),
  );
}

/** The newest events first, capped, for the feed. */
export function feedOf(events: LiveEvent[], selected: string, limit = 12): LiveEvent[] {
  return dedupeOutcomes(filterByProject(events, selected))
    .slice()
    .sort((a, b) => b.id - a.id)
    .slice(0, limit);
}

/** The saved choice; with no list to check against, any saved key is kept until the server corrects it. */
export function rememberedProject(valid: string[] = []): string {
  try {
    const saved = window.localStorage.getItem(STORE);
    if (saved && (saved === ALL || valid.length === 0 || valid.includes(saved))) return saved;
  } catch {
    /* storage can be blocked; the default is fine */
  }
  return ALL;
}

export function rememberProject(key: string): void {
  try {
    window.localStorage.setItem(STORE, key);
  } catch {
    /* ignore */
  }
}

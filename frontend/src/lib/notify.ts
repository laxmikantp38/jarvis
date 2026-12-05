import type { FeedItem } from "./workTypes";

export const CHIPS: [string, string][] = [
  ["all", "All"],
  ["tasks", "Tasks"],
  ["approvals", "Approvals"],
  ["development", "Development"],
  ["marketing", "Marketing"],
  ["videos", "Videos"],
  ["alarms", "Alarms"],
  ["system", "System"],
];

export const CATEGORY_TONE: Record<string, string> = {
  tasks: "#00BFFF",
  approvals: "#FFB547",
  development: "#895CFF",
  marketing: "#20D98A",
  videos: "#FF4D5E",
  alarms: "#FFB547",
  system: "#94A8BA",
};

/** The entries a chip shows; All shows every one. */
export function byChip(items: FeedItem[], chip: string): FeedItem[] {
  return chip === "all" ? items : items.filter((i) => i.categories.includes(chip));
}

/** An entry belongs to a selection when nothing is selected, it names no workspace, or it names that one. */
export function inWorkspace(item: Pick<FeedItem, "project">, selected: string): boolean {
  return selected === "all" || !item.project || item.project === selected;
}

export function countsOf(items: FeedItem[]): Record<string, number> {
  return Object.fromEntries(CHIPS.map(([id]) => [id, byChip(items, id).length]));
}

/**
 * Read state is kept in this browser as the ids that were read. `upTo` is only a mark left by an
 * earlier version (everything at or below it counts as read); nothing sets it any more, because a
 * mark would also cover other workspaces' older entries that were never on screen.
 */
export interface ReadState {
  upTo: number;
  ids: number[];
}

const STORE = "ui.notifications.read";
export const READ_CHANGED = "ui.notifications.read.changed";
const KEEP = 5000;

export function loadRead(): ReadState {
  try {
    const raw = JSON.parse(window.localStorage.getItem(STORE) ?? "null") as Partial<ReadState> | null;
    if (raw && typeof raw.upTo === "number" && Array.isArray(raw.ids)) {
      return { upTo: raw.upTo, ids: raw.ids.filter((n) => typeof n === "number") };
    }
  } catch {
    /* storage can be blocked or hold something else */
  }
  return { upTo: 0, ids: [] };
}

export function saveRead(state: ReadState): void {
  try {
    window.localStorage.setItem(STORE, JSON.stringify({ upTo: state.upTo, ids: state.ids.slice(-KEEP) }));
    window.dispatchEvent(new Event(READ_CHANGED)); // the shell's bell recounts in this tab too
  } catch {
    /* ignore */
  }
}

export const isRead = (state: ReadState, id: number): boolean => id <= state.upTo || state.ids.includes(id);

export function markOne(state: ReadState, id: number): ReadState {
  return isRead(state, id) ? state : { ...state, ids: [...state.ids, id] };
}

/** Marks exactly the entries given (the ones on screen under the current workspace), no others. */
export function markAll(state: ReadState, items: Pick<FeedItem, "id">[]): ReadState {
  const known = new Set(state.ids);
  return { ...state, ids: [...state.ids, ...items.map((i) => i.id).filter((id) => !known.has(id))] };
}

/** Forget ids older than anything the feed still lists: they can never be shown again. */
export function pruneRead(state: ReadState, oldestListed: number): ReadState {
  return { ...state, ids: state.ids.filter((id) => id >= oldestListed) };
}

export const unreadOf = (state: ReadState, items: FeedItem[]): number =>
  items.filter((i) => !isRead(state, i.id)).length;

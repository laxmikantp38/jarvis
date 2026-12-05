/** Words and tones the activity log shares between the list and the drawer. */

export const STATUS_TONE: Record<string, string> = {
  ok: "ok", failed: "bad", refused: "bad", cancelled: "dim", waiting: "warn", running: "cyan", skipped: "dim",
  pass: "ok", fail: "bad", unclear: "warn",
};

export const STATUS_WORD: Record<string, string> = {
  ok: "Done", failed: "Failed", refused: "Refused", cancelled: "Cancelled", waiting: "Waiting on you", running: "Running",
};

export const MODULE_WORD: Record<string, string> = {
  command: "Commands", task: "Tasks", agent: "Employees", tool: "Tools", model: "Model calls", qa: "QA",
  approval: "Approvals", system: "System", memory: "Memory", alarm: "Alarms", meeting: "Meetings",
};

/** 950 ms, 4.2 s, 3 m 10 s, 1 h 5 m. */
export function took(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "";
  if (ms < 1000) return `${ms} ms`;
  const seconds = ms / 1000;
  if (seconds < 60) return `${seconds.toFixed(seconds < 10 ? 1 : 0)} s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} m ${Math.round(seconds % 60)} s`;
  return `${Math.floor(minutes / 60)} h ${minutes % 60} m`;
}

export const nameOf = (names: Record<string, string>, key: string) => names[key] ?? key;

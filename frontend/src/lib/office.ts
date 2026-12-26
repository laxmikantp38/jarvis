/** The Virtual Office's rules, kept free of React and Three.js so they can be tested on their own. */

export type Pose = "idle" | "working" | "thinking" | "reviewing" | "waiting" | "paused" | "completed" | "error";

export interface PoseInput {
  /** The presence state: idle, thinking, working, reviewing, waiting on you, blocked, paused or error. */
  state: string;
  /** The status of the employee's current job, when there is one. */
  jobStatus?: string;
  /** A job of theirs finished or failed a moment ago, from the event stream. */
  flash?: "completed" | "failed" | null;
}

/**
 * What an employee's avatar does, from real data only. A failure outranks everything, then
 * waiting for the owner, then a brief celebration, then planning and working; nothing at all is idle.
 */
export function poseOf({ state, jobStatus = "", flash = null }: PoseInput): Pose {
  if (flash === "failed" || jobStatus === "failed" || state === "blocked" || state === "error") return "error";
  if (jobStatus === "waiting_approval" || jobStatus === "waiting_input" || state === "waiting on you") return "waiting";
  if (flash === "completed") return "completed";
  if (state === "reviewing") return "reviewing";
  if (state === "paused") return "paused";
  if (jobStatus === "planning" || state === "thinking") return "thinking";
  if (jobStatus === "in_progress" || state === "working") return "working";
  return "idle";
}

export const POSE_LABEL: Record<Pose, string> = {
  idle: "Idle",
  working: "Working",
  thinking: "Planning",
  reviewing: "Reviewing",
  waiting: "Needs approval",
  paused: "Paused",
  completed: "Done",
  error: "Blocked",
};

/** The status chip colour of each pose: the board's tokens, amber for waiting. */
export const POSE_COLOUR: Record<Pose, string> = {
  idle: "#94A8BA",
  working: "#00BFFF",
  thinking: "#895CFF",
  reviewing: "#FF7AE0",
  waiting: "#FFB547",
  paused: "#6E8BFF",
  completed: "#20D98A",
  error: "#FF4D5E",
};

export const POSE_TONE: Record<Pose, string> = {
  idle: "dim", working: "cyan", thinking: "violet", reviewing: "violet", waiting: "warn", paused: "dim", completed: "ok", error: "bad",
};

/** How long the "just finished" or "just failed" pose lasts. */
export const FLASH_MS = 6000;

/** Everyone with a place in the office, in the roster's order: the assistant's desk, the four painted cabins, then the growth officer's coded cabin. Anyone else has none. */
export const CABIN_ORDER = ["assistant", "engineer", "qa", "manager", "producer", "growth"] as const;
export type CabinKey = (typeof CABIN_ORDER)[number];

export function cabinKeys(keys: string[]): CabinKey[] {
  return CABIN_ORDER.filter((k) => keys.includes(k));
}

/** The members with a portrait in the design art; anyone else gets the initials avatar. */
/** Bumped whenever the portraits are replaced, so a cached old face is never shown. */
export const PORTRAITS = "2026-12-14";

const PAINTED = new Set(["chief", "assistant", "engineer", "qa", "manager", "producer", "growth"]);

/** Members whose cabin is built in code over the picture (the painted scene has no fifth cabin). Their portraits are photos like everyone else's. */
export const CODED_CABIN = new Set<string>(["growth"]);

/** The portrait file of a member: the design art's webp (office crop or team card). */
function artFile(kind: string, key: string): string {
  return `${kind}-${key}.webp`;
}

/** The seated card at the meeting table: the painted cut-out, or the photo crop for a coded-cabin member. */
export function meetArt(key: string): string {
  return `/assets/studio/design/meet-${key}.webp?v=${PORTRAITS}`;
}

/** A member's portrait from the design art (`office` crop or `team` card), or "" when the art has none. */
export function artOf(kind: "office" | "team", key: string): string {
  return PAINTED.has(key) ? `/assets/studio/design/${artFile(kind, key)}?v=${PORTRAITS}` : "";
}

/**
 * What an employee's status bar says, from the real pose: a working QA is testing, a working
 * producer is creating, anything waiting on the owner is waiting. One word and its colour.
 */
export function statusWord(key: string, pose: Pose): { word: string; colour: string } {
  if (pose === "working") {
    if (key === "qa") return { word: "TESTING", colour: "#35A7FF" };
    if (key === "producer") return { word: "CREATING", colour: "#20D98A" };
    return { word: "WORKING", colour: "#20D98A" };
  }
  const word = { idle: "IDLE", thinking: "PLANNING", reviewing: "REVIEWING", waiting: "WAITING", paused: "PAUSED", completed: "DONE", error: "BLOCKED" }[pose] ?? "IDLE";
  const colour = pose === "thinking" ? "#A07BFF" : POSE_COLOUR[pose];
  return { word, colour };
}

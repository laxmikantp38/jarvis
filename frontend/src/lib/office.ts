/** The Virtual Office's rules, kept free of React and Three.js so they can be tested on their own. */

export type Pose = "idle" | "working" | "thinking" | "waiting" | "completed" | "error";

export interface PoseInput {
  /** The presence state from the overview: idle, thinking, working, waiting on you or blocked. */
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
  if (flash === "failed" || jobStatus === "failed" || state === "blocked") return "error";
  if (jobStatus === "waiting_approval" || jobStatus === "waiting_input" || state === "waiting on you") return "waiting";
  if (flash === "completed") return "completed";
  if (jobStatus === "planning" || state === "thinking") return "thinking";
  if (jobStatus === "in_progress" || state === "working") return "working";
  return "idle";
}

export const POSE_LABEL: Record<Pose, string> = {
  idle: "Idle",
  working: "Working",
  thinking: "Planning",
  waiting: "Needs approval",
  completed: "Done",
  error: "Blocked",
};

/** The status chip colour of each pose: the board's tokens, amber for waiting. */
export const POSE_COLOUR: Record<Pose, string> = {
  idle: "#94A8BA",
  working: "#00BFFF",
  thinking: "#895CFF",
  waiting: "#FFB547",
  completed: "#20D98A",
  error: "#FF4D5E",
};

export const POSE_TONE: Record<Pose, string> = {
  idle: "dim", working: "cyan", thinking: "violet", waiting: "warn", completed: "ok", error: "bad",
};

/** How long the "just finished" or "just failed" pose lasts. */
export const FLASH_MS = 6000;

/** Everyone with a place in the office, in the roster's order: the assistant's desk, then the four cabins. Anyone else has none. */
export const CABIN_ORDER = ["assistant", "engineer", "qa", "manager", "producer"] as const;
export type CabinKey = (typeof CABIN_ORDER)[number];

export function cabinKeys(keys: string[]): CabinKey[] {
  return CABIN_ORDER.filter((k) => keys.includes(k));
}

/** The members painted into the design's art; anyone else (the assistant, until a photo is cast) gets the initials avatar. */
const PAINTED = new Set(["engineer", "qa", "manager", "producer"]);

/** A member's portrait from the design art (`office` crop or `team` card), or "" when the art has none. */
export function artOf(kind: "office" | "team", key: string): string {
  return PAINTED.has(key) ? `/assets/studio/design/${kind}-${key}.webp` : "";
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
  const word = { idle: "IDLE", thinking: "PLANNING", waiting: "WAITING", completed: "DONE", error: "BLOCKED" }[pose] ?? "IDLE";
  const colour = pose === "thinking" ? "#A07BFF" : POSE_COLOUR[pose];
  return { word, colour };
}

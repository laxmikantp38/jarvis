/** The rules that turn real state into animation: free of React so they can be tested on their own. */
import type { Pose } from "./office";
import type { LiveEvent } from "./types";
import type { VoicePhase } from "./voiceState";

/**
 * "idle" is the calm default: nothing is happening, so everything runs slowly and gently. "listening" is the
 * microphone really recording. The others are commands at work. Everything but idle runs fast.
 */
export type CoreState = "idle" | "listening" | "thinking" | "speaking" | "working";

/**
 * What the core does. The command bar's own phase wins (it is happening right now); otherwise the chief's
 * real work: a running job (from the overview or from the chief's job events, so a Telegram command counts)
 * is "working", a plan in progress is "thinking". Everything else is listening.
 */
export function coreStateOf(phase: VoicePhase, chiefState: string, chiefBusy = false): CoreState {
  if (phase === "speaking") return "speaking";
  if (phase === "thinking") return "thinking";
  if (phase === "listening") return "listening";
  if (chiefState === "working" || chiefBusy) return "working";
  if (chiefState === "thinking") return "thinking";
  return "idle";
}

/** Is a command at work (the strong state)? */
export const isCommand = (core: CoreState): boolean => core !== "idle";

const STARTS = new Set(["task.started", "agent.started"]);
const ENDS = new Set(["task.completed", "task.failed", "agent.completed"]);

/** Whether the chief has a job running after this event, from the event stream alone. */
export function chiefBusyAfter(busy: boolean, event: Pick<LiveEvent, "type" | "member"> | null): boolean {
  if (!event || event.member !== "chief") return busy;
  if (STARTS.has(event.type)) return true;
  if (ENDS.has(event.type)) return false;
  return busy;
}

/** The calm speed of everything when nothing is happening, as a multiple of the old listening speed. */
export const CALM = 0.4;

/** How fast the centre hologram moves in each state (1 was the old listening speed; idle is calm). */
export const CORE_RATE: Record<CoreState, number> = { idle: CALM, listening: 2.2, speaking: 2, working: 2.6, thinking: 3 };

/** How fast the shared background moves: calm when idle, mildly quicker while an employee works, fast with the chief. */
export const BG_RATE: Record<CoreState, number> = { idle: CALM, listening: 1.6, speaking: 1.5, working: 1.8, thinking: 2 };
export const BG_EMPLOYEE_BOOST = 1.2;

export function bgRateOf(core: CoreState, anyEmployeeWorking: boolean): number {
  return core === "idle" && anyEmployeeWorking ? CALM * BG_EMPLOYEE_BOOST : BG_RATE[core];
}

/** An employee's own speed: fast only while their own job is running or being planned, calm for everyone else. */
export function employeeSpeed(pose: Pose): number {
  return pose === "working" || pose === "thinking" || pose === "reviewing" ? 1 : CALM;
}

/** One speed multiplier eased toward its target (about 0.8 s to settle), applied to a shared clock as dt * speed. */
export const EASE_MS = 270;
export function easeTo(current: number, target: number, dtMs: number): number {
  const k = 1 - Math.exp(-dtMs / EASE_MS);
  const next = current + (target - current) * k;
  return Math.abs(next - target) < 0.002 ? target : next;
}

export type Phase = "typing" | "thinking" | "writing";

/** How long the next stretch of typing (4-8 s), thinking (2-4 s) or writing notes (3-5 s) lasts; planning leans to thinking. `rnd` is 0..1. */
export function phaseMs(phase: Phase, planning: boolean, rnd: number): number {
  const [lo, hi] = phase === "writing" ? [3, 5] : phase === "typing" ? (planning ? [4, 5] : [6, 8]) : planning ? [3, 4] : [2, 3];
  return Math.round((lo + (hi - lo) * rnd) * 1000);
}

/** The phase after this one: typing and thinking take turns; writing goes back to typing. */
export const otherPhase = (phase: Phase): Phase => (phase === "typing" ? "thinking" : "typing");

/** The phase after this one in a working cycle: typing, thinking, typing, writing notes, and round again. */
export const nextWorkPhase = (phase: Phase, step: number): Phase => (phase === "typing" ? (step % 2 === 0 ? "writing" : "thinking") : "typing");

export type Screen = "code" | "tests" | "planner" | "timeline";
export type Glow = "ok" | "bad" | "warn" | "violet" | "work";

export interface EmployeeFx {
  /** Breathing and a slight head sway: whenever anyone is at their desk. */
  breathe: boolean;
  /** Forearms and hands typing. */
  typing: boolean;
  /** The head turns between screens. */
  headTurn: boolean;
  /** Content that moves on the work screen: only while a real job is running. */
  screen: Screen | null;
  /** The ring light glows (creator). */
  ringLight: boolean;
  /** At work (a job running or being planned): alternates typing and thinking, and runs at its own fast speed. */
  working: boolean;
  /** Resting: leaning back, head tilted, monitors dimmed to a screensaver glow. */
  resting: boolean;
  /** Planning leans toward thinking, a running job toward typing. */
  planning: boolean;
  /** A coloured pulse on the cabin and the status bar. */
  glow: Glow | null;
}

const WORK_SCREEN: Record<string, Screen> = { engineer: "code", qa: "tests", manager: "planner", producer: "timeline" };

/** What one employee does, from the real pose of the office state mapping. */
export function employeeFx(key: string, pose: Pose): EmployeeFx {
  const fx: EmployeeFx = {
    breathe: true, typing: false, headTurn: false, screen: null, ringLight: false, glow: null,
    working: false, resting: pose !== "working" && pose !== "thinking" && pose !== "reviewing", planning: pose === "thinking",
  };
  if (pose === "working" || pose === "thinking" || pose === "reviewing") {
    fx.working = true;
    fx.screen = WORK_SCREEN[key] ?? null;
    fx.typing = key !== "qa";
    fx.headTurn = key === "qa";
    fx.ringLight = key === "producer" && pose === "working";
    fx.glow = "work";
  } else if (pose === "waiting") fx.glow = "warn";
  else if (pose === "completed") fx.glow = "ok";
  else if (pose === "error") fx.glow = "bad";
  return fx;
}

export const GLOW_COLOUR: Record<Glow, string> = { ok: "#20D98A", bad: "#FF4D5E", warn: "#FFB547", violet: "#895CFF", work: "#00BFFF" };

import { describe, expect, it } from "vitest";
import type { Pose } from "./office";
import { BG_RATE, CALM, CORE_RATE, bgRateOf, coreStateOf, easeTo, employeeFx, employeeSpeed, otherPhase, phaseMs } from "./stateMap";

const IDLE = { engineer: "idle", qa: "idle", manager: "idle", producer: "idle" } as Record<string, Pose>;
const speeds = (mine: Record<string, Pose>) => Object.fromEntries(Object.entries(mine).map(([k, p]) => [k, employeeSpeed(p)]));

describe("speed selection", () => {
  it("all idle: the core, the background and every employee are calm", () => {
    expect(CORE_RATE[coreStateOf("idle", "idle")]).toBe(CALM);
    expect(bgRateOf(coreStateOf("idle", "idle"), false)).toBe(CALM);
    expect(Object.values(speeds(IDLE))).toEqual([CALM, CALM, CALM, CALM]);
  });

  it("the chief working: the core and the background run fast", () => {
    const core = coreStateOf("idle", "working");
    expect(CORE_RATE[core]).toBeGreaterThan(2);
    expect(bgRateOf(core, false)).toBe(BG_RATE.working);
    expect(bgRateOf(core, false)).toBeGreaterThan(1.5);
  });

  it("only the engineer working: the engineer is fast, the others calm, the background gains only a mild 20%", () => {
    const s = speeds({ ...IDLE, engineer: "working" });
    expect(s.engineer).toBe(1);
    expect([s.qa, s.manager, s.producer]).toEqual([CALM, CALM, CALM]);
    expect(CORE_RATE[coreStateOf("idle", "idle")]).toBe(CALM);
    expect(bgRateOf("idle", true)).toBeCloseTo(CALM * 1.2);
  });

  it("planning counts as working; waiting, done and blocked do not", () => {
    expect(employeeSpeed("thinking")).toBe(1);
    for (const pose of ["waiting", "completed", "error", "idle"] as const) expect(employeeSpeed(pose)).toBe(CALM);
  });

  it("mic recording, a command in flight and a spoken reply are all fast", () => {
    for (const phase of ["listening", "thinking", "speaking"] as const) {
      expect(CORE_RATE[coreStateOf(phase, "idle")]).toBeGreaterThanOrEqual(2);
      expect(bgRateOf(coreStateOf(phase, "idle"), false)).toBeGreaterThan(1.4);
    }
  });

  it("eases a speed change over about 0.8 s without a jump", () => {
    let now = CALM;
    expect(easeTo(now, 2.6, 16) - now).toBeLessThan(0.4);
    for (let t = 0; t < 800; t += 16) now = easeTo(now, 2.6, 16);
    expect(now).toBeGreaterThan(2.4);
    for (let t = 0; t < 2000; t += 16) now = easeTo(now, 2.6, 16);
    expect(now).toBe(2.6);
  });
});

describe("work and rest", () => {
  it("a running job leans to typing, a planning job to thinking; everyone else rests", () => {
    expect(employeeFx("engineer", "working")).toMatchObject({ working: true, planning: false, resting: false });
    expect(employeeFx("engineer", "thinking")).toMatchObject({ working: true, planning: true, resting: false });
    for (const pose of ["idle", "waiting", "completed", "error"] as const) {
      expect(employeeFx("engineer", pose)).toMatchObject({ working: false, resting: true });
    }
  });

  it("typing bursts last 4-8 s and thinking pauses 2-4 s, and planning thinks longer", () => {
    for (const planning of [false, true]) {
      for (const rnd of [0, 0.5, 1]) {
        expect(phaseMs("typing", planning, rnd)).toBeGreaterThanOrEqual(4000);
        expect(phaseMs("typing", planning, rnd)).toBeLessThanOrEqual(8000);
        expect(phaseMs("thinking", planning, rnd)).toBeGreaterThanOrEqual(2000);
        expect(phaseMs("thinking", planning, rnd)).toBeLessThanOrEqual(4000);
      }
    }
    expect(phaseMs("thinking", true, 0.5)).toBeGreaterThan(phaseMs("thinking", false, 0.5));
    expect(phaseMs("typing", false, 0.5)).toBeGreaterThan(phaseMs("typing", true, 0.5));
    expect(otherPhase("typing")).toBe("thinking");
    expect(otherPhase("thinking")).toBe("typing");
  });
});

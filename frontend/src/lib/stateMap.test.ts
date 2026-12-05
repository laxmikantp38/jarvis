import { afterEach, describe, expect, it } from "vitest";
import type { Pose } from "./office";
import { CORE_RATE, chiefBusyAfter, coreStateOf, employeeFx, isCommand } from "./stateMap";
import { barLevels, beginInflight, endInflight, levelOf, phaseOf, resetVoice, rmsOf, setListening, setSpeaking } from "./voiceState";

afterEach(() => resetVoice());

describe("core state", () => {
  it("is idle (calm) by default; listening is only the real microphone", () => {
    expect(coreStateOf("idle", "idle")).toBe("idle");
    expect(coreStateOf("idle", "waiting on you")).toBe("idle");
    expect(coreStateOf("idle", "blocked")).toBe("idle");
    expect(coreStateOf("listening", "idle")).toBe("listening");
    expect(isCommand("idle")).toBe(false);
    expect(isCommand("listening")).toBe(true);
  });

  it("is a command at work while the chief has a job or a plan", () => {
    expect(coreStateOf("idle", "working")).toBe("working");
    expect(coreStateOf("idle", "thinking")).toBe("thinking");
    expect(coreStateOf("idle", "idle", true)).toBe("working");
    expect(isCommand("working")).toBe(true);
  });

  it("lets the command bar phase win", () => {
    expect(coreStateOf("listening", "working")).toBe("listening");
    expect(coreStateOf("thinking", "idle")).toBe("thinking");
    expect(coreStateOf("speaking", "working")).toBe("speaking");
  });

  it("counts a command from elsewhere through the chief's job events only", () => {
    const ev = (type: string, member = "chief") => ({ type, member });
    expect(chiefBusyAfter(false, ev("task.started"))).toBe(true);
    expect(chiefBusyAfter(true, ev("task.completed"))).toBe(false);
    expect(chiefBusyAfter(true, ev("agent.completed"))).toBe(false);
    expect(chiefBusyAfter(false, ev("agent.started"))).toBe(true);
    expect(chiefBusyAfter(false, ev("task.started", "engineer"))).toBe(false);
    expect(chiefBusyAfter(true, ev("task.progress"))).toBe(true);
    expect(chiefBusyAfter(true, null)).toBe(true);
  });

  it("runs at the calm 0.4 speed when idle and fast in every command state", () => {
    expect(CORE_RATE.idle).toBe(0.4);
    for (const fast of ["listening", "speaking", "working", "thinking"] as const) {
      expect(CORE_RATE[fast] / CORE_RATE.idle).toBeGreaterThanOrEqual(5);
    }
    expect(CORE_RATE.thinking).toBeLessThanOrEqual(3);
  });
});

describe("voice phase", () => {
  it("is listening while recording, thinking while a command is in flight, speaking while a reply plays", () => {
    expect(phaseOf()).toBe("idle");
    beginInflight();
    expect(phaseOf()).toBe("thinking");
    setSpeaking(true);
    expect(phaseOf()).toBe("speaking");
    setListening(true);
    expect(phaseOf()).toBe("listening");
    setListening(false);
    setSpeaking(false);
    expect(phaseOf()).toBe("thinking");
    endInflight();
    expect(phaseOf()).toBe("idle");
  });

  it("counts overlapping commands", () => {
    beginInflight();
    beginInflight();
    endInflight();
    expect(phaseOf()).toBe("thinking");
    endInflight();
    endInflight();
    expect(phaseOf()).toBe("idle");
  });
});

describe("employee animation from the real pose", () => {
  const poses: Pose[] = ["idle", "working", "thinking", "waiting", "completed", "error"];
  const keys = ["engineer", "qa", "manager", "producer"];

  it("everyone breathes at their desk, whatever the pose", () => {
    for (const key of keys) for (const pose of poses) expect(employeeFx(key, pose).breathe).toBe(true);
  });

  it("nobody types, scrolls or ticks unless a job is running or being planned", () => {
    for (const key of keys) {
      for (const pose of poses.filter((p) => p !== "working" && p !== "thinking")) {
        const fx = employeeFx(key, pose);
        expect(fx.typing || fx.headTurn || fx.ringLight).toBe(false);
        expect(fx.screen).toBeNull();
      }
    }
  });

  it("each role has its own work when working", () => {
    expect(employeeFx("engineer", "working")).toMatchObject({ typing: true, screen: "code", headTurn: false });
    expect(employeeFx("qa", "working")).toMatchObject({ typing: false, screen: "tests", headTurn: true });
    expect(employeeFx("manager", "working")).toMatchObject({ typing: true, screen: "planner" });
    expect(employeeFx("producer", "working")).toMatchObject({ typing: true, screen: "timeline", ringLight: true });
  });

  it("completed is green, failed is red, waiting is amber, idle has no pulse, and work has its own soft one", () => {
    expect(employeeFx("qa", "completed").glow).toBe("ok");
    expect(employeeFx("qa", "error").glow).toBe("bad");
    expect(employeeFx("qa", "waiting").glow).toBe("warn");
    expect(employeeFx("qa", "idle").glow).toBeNull();
    expect(employeeFx("qa", "working").glow).toBe("work");
    expect(employeeFx("qa", "thinking").glow).toBe("work");
  });
});

describe("audio levels from an analyser", () => {
  const fake = (fill: (b: Uint8Array) => void) => ({
    fftSize: 256,
    frequencyBinCount: 128,
    getByteTimeDomainData: fill,
    getByteFrequencyData: fill,
  });

  it("reads silence as 0 and a loud signal as a high level", () => {
    expect(rmsOf(new Uint8Array(64).fill(128))).toBe(0);
    expect(levelOf(fake((b) => b.fill(128)))).toBe(0);
    expect(levelOf(fake((b) => b.forEach((_, i) => (b[i] = i % 2 ? 255 : 1))))).toBeGreaterThan(0.9);
    expect(levelOf(null)).toBe(0);
  });

  it("turns frequency bins into one height per bar, 0 with no analyser", () => {
    expect(barLevels(null, 10)).toEqual(new Array(10).fill(0));
    const loudLow = fake((b) => b.forEach((_, i) => (b[i] = i < 20 ? 220 : 0)));
    const bars = barLevels(loudLow, 10);
    expect(bars).toHaveLength(10);
    expect(bars[0]).toBeGreaterThan(0.5);
    expect(bars[9]).toBe(0);
  });
});

import { act, cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { BEAT_MS, beatOf, usePace } from "./pace";
import { useRest } from "./rest";

const loop = (name: string, iterations = Infinity) => ({ animationName: name, playState: "paused", playbackRate: 1, currentTime: 0, effect: { getComputedTiming: () => ({ iterations }) } });
let moving: ReturnType<typeof loop>[];

function Page() {
  useRest();
  usePace();
  return null;
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "requestAnimationFrame", "cancelAnimationFrame", "performance", "Date"] });
  moving = [loop("life-look"), loop("fx-plant"), loop("modal-in", 1)];
  Object.defineProperty(document, "getAnimations", { configurable: true, value: () => moving });
  vi.spyOn(document, "hasFocus").mockReturnValue(true);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  Reflect.deleteProperty(document, "getAnimations");
});

it("moves every loop on together, and leaves one-time animations to the browser", () => {
  render(<Page />);
  expect(document.documentElement.dataset.paced).toBe("on");
  act(() => void vi.advanceTimersByTime(1000));
  const [life, plant, once] = moving.map((a) => a.currentTime);
  expect(life).toBeGreaterThan(700);
  expect(life).toBeLessThan(1200);
  expect(plant).toBe(life);
  expect(once).toBe(0);
});

it("stands still while the page rests, so an idle computer stays cool", () => {
  render(<Page />);
  act(() => void vi.advanceTimersByTime(21_000));
  const before = moving.map((a) => a.currentTime);
  act(() => void vi.advanceTimersByTime(3000));
  expect(moving.map((a) => a.currentTime)).toEqual(before);
});

it("counts beats", () => {
  expect(beatOf(BEAT_MS - 1)).toBe(0);
  expect(beatOf(BEAT_MS)).toBe(1);
});

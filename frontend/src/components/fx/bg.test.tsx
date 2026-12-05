import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { reloadAnimations, setAnimations } from "../../lib/motion";
import { BackdropFx } from "./BackdropFx";
import { LIGHTS_MAX, makeBg, pointAt } from "./bg";
import { BACKDROP_BG, OFFICE_BG } from "./bgSpecs";
import { governFrame, qualityNow, resetQuality } from "./quality";

vi.mock("../../lib/live", () => ({ useLive: () => ({ lastEvent: null, refresh: vi.fn(), overview: { name: "X", team: [{ key: "chief", state: "idle" }] } }) }));

beforeEach(() => {
  localStorage.clear();
  reloadAnimations();
  resetQuality();
});
afterEach(() => {
  cleanup();
  localStorage.clear();
  reloadAnimations();
});

it("keeps full quality at a steady 60 fps and scales down when the rate stays under 50", () => {
  for (let t = 1000; t <= 4000; t += 16.7) governFrame(t);
  expect(qualityNow()).toBe(1);
  resetQuality();
  for (let t = 1000; t <= 5000; t += 33.3) governFrame(t);
  expect(qualityNow()).toBeLessThan(1);
  expect(qualityNow()).toBeGreaterThanOrEqual(0.25);
});

it("does not count a hidden tab or a long stall as a slow frame rate", () => {
  for (let t = 1000; t <= 1900; t += 16.7) governFrame(t);
  governFrame(9000);
  for (let t = 9016; t <= 10100; t += 16.7) governFrame(t);
  expect(qualityNow()).toBe(1);
});

it("walks a neon path to the point at a distance, without allocating", () => {
  const spec = { pts: [0, 0, 10, 0, 10, 10], colour: "1,1,1", speed: 1 };
  const bg = makeBg({ ...OFFICE_BG, paths: [spec] });
  const out = { x: -1, y: -1 };
  pointAt(spec, bg.cum[0], 5, out);
  expect(out).toEqual({ x: 5, y: 0 });
  pointAt(spec, bg.cum[0], 15, out);
  expect(out).toEqual({ x: 10, y: 5 });
  expect(bg.total[0]).toBe(20);
});

it("twinkling lights sit inside the window areas of the picture", () => {
  for (const spec of [OFFICE_BG, BACKDROP_BG]) {
    const bg = makeBg(spec);
    expect(bg.lights).toHaveLength(LIGHTS_MAX);
    for (const l of bg.lights) {
      expect(spec.windows.some((w) => l.x >= w[0] && l.x <= w[0] + w[2] && l.y >= w[1] && l.y <= w[1] + w[3])).toBe(true);
    }
  }
});

it("the backdrop layer mounts with animations on and renders nothing when they are off", () => {
  expect(render(<BackdropFx />).container.querySelector('[data-fx="backdrop"]')).not.toBeNull();
  cleanup();
  setAnimations(false);
  expect(render(<BackdropFx />).container.innerHTML).toBe("");
});

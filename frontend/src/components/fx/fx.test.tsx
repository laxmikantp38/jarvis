import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { CommandBar } from "../CommandBar";
import { reloadAnimations, setAnimations } from "../../lib/motion";
import { Count } from "./Count";
import { HeroFx } from "./HeroFx";
import { OfficeFx } from "./OfficeFx";
import { Sweep } from "./Sweep";

const chief = { key: "chief", state: "idle" };
vi.mock("../../lib/live", () => ({
  useLive: () => ({ lastEvent: null, refresh: vi.fn(), overview: { name: "X", team: [chief] } }),
  ALL: "all",
}));

const members = [
  { key: "engineer", pose: "working" as const },
  { key: "qa", pose: "waiting" as const },
  { key: "manager", pose: "error" as const },
  { key: "producer", pose: "completed" as const },
];

beforeEach(() => {
  localStorage.clear();
  reloadAnimations();
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ profile: { spoken_replies: false } }) })));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
  reloadAnimations();
});

it("mounts the motion layers when animations are on", () => {
  const { container } = render(<><HeroFx /><Sweep /><OfficeFx members={members} door={{ key: "", n: 0 }} /></>);
  expect(container.querySelector('[data-fx="core"]')).not.toBeNull();
  expect(container.querySelector('[data-fx="sweep"]')).not.toBeNull();
  expect(container.querySelector('[data-fx="office"]')).not.toBeNull();
  expect(container.querySelector('[data-screen="code"]')).not.toBeNull();
  expect(container.querySelector('[data-glow="warn"]')).not.toBeNull();
  expect(container.querySelector('[data-glow="bad"]')).not.toBeNull();
  expect(container.querySelector('[data-glow="ok"]')).not.toBeNull();
});

it("renders no motion layer at all when the Animations switch is off", () => {
  setAnimations(false);
  const { container } = render(<><HeroFx /><Sweep /><OfficeFx members={members} door={{ key: "qa", n: 1 }} /></>);
  expect(container.querySelector("[data-fx]")).toBeNull();
  container.querySelectorAll("[data-figure-of]").forEach((f) => expect(f.getAttribute("data-mood")).toBe("still"));
  expect(document.documentElement.dataset.motion).toBe("off");
});

it("a rested office shows only idle breathing: no work screens, no pulses", () => {
  const idle = members.map((m) => ({ ...m, pose: "idle" as const }));
  const { container } = render(<OfficeFx members={idle} door={{ key: "", n: 0 }} />);
  expect(container.querySelector('[data-screen="code"]')).toBeNull();
  expect(container.querySelector('[data-screen="tests"]')).toBeNull();
  expect(container.querySelector("[data-glow]")).toBeNull();
  expect(container.querySelectorAll('[data-activity="rest"]').length).toBe(4);
  expect(container.querySelectorAll('[data-fx="cabin-portrait"], [data-fx="empty-chair"]').length).toBe(0);
});

it("clicking a cabin shows the door glow on that cabin", () => {
  const { container } = render(<OfficeFx members={members} door={{ key: "qa", n: 1 }} />);
  expect(container.querySelector(".fx-door")).not.toBeNull();
});

it("a counter shows its value, and the new one once it has counted", async () => {
  const frames: FrameRequestCallback[] = [];
  vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => frames.push(cb));
  vi.stubGlobal("cancelAnimationFrame", () => undefined);
  const { container, rerender } = render(<Count value={4} />);
  expect(container.textContent).toBe("4");
  rerender(<Count value={10} />);
  for (let t = 0, i = 0; i < 80; i++, t += 20) {
    const next = frames.splice(0);
    await act(async () => next.forEach((cb) => cb(t)));
  }
  expect(container.textContent).toBe("10");
});

it("a counter with animations off jumps straight to the new value", () => {
  setAnimations(false);
  const { container, rerender } = render(<Count value={4} />);
  rerender(<Count value={9} />);
  expect(container.textContent).toBe("9");
});

it("the command bar menu has an Animations switch that is remembered per browser", () => {
  render(<MemoryRouter><CommandBar /></MemoryRouter>);
  fireEvent.click(screen.getByLabelText("More options"));
  const box = screen.getByLabelText("Animations") as HTMLInputElement;
  expect(box.checked).toBe(true);
  fireEvent.click(box);
  expect(box.checked).toBe(false);
  expect(localStorage.getItem("assistant.animations")).toBe("0");
  expect(document.documentElement.dataset.motion).toBe("off");
  fireEvent.click(box);
  expect(localStorage.getItem("assistant.animations")).toBe("1");
});

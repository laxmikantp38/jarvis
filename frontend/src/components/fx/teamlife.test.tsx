import { act, cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { reloadAnimations, setAnimations } from "../../lib/motion";
import { OfficeFx } from "./OfficeFx";
import { showFor, stagesFor } from "./TeamLife";

// The team is painted in the picture; these cover the work cycle that drives their screens and speed,
// and the meeting (cabin dimmed, a seated card at the table).

vi.mock("../../lib/live", () => ({
  useLive: () => ({ lastEvent: null, refresh: vi.fn(), overview: { name: "X", team: [{ key: "chief", state: "idle" }] } }),
  ALL: "all",
}));

const FOUR = ["engineer", "qa", "manager", "producer"];
const door = { key: "", n: 0 };

beforeEach(() => {
  localStorage.clear();
  reloadAnimations();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  localStorage.clear();
  reloadAnimations();
});

it("a working employee types first, then pauses to think, then types again; their screens follow", async () => {
  vi.useFakeTimers();
  const { container } = render(<OfficeFx members={[{ key: "engineer", pose: "working" }]} door={door} />);
  expect(container.querySelector('[data-activity="typing"] [data-screen="code"]')).not.toBeNull();
  await act(async () => {
    vi.advanceTimersByTime(8100);
  });
  expect(container.querySelector('[data-activity="typing"]')).toBeNull();
  expect(container.querySelector('[data-activity="thinking"] [data-screen="paused"]')).not.toBeNull();
  await act(async () => {
    vi.advanceTimersByTime(4100);
  });
  expect(container.querySelector('[data-activity="typing"] [data-screen="code"]')).not.toBeNull();
});

it("only the employee at work is on the fast cycle; the other rests", () => {
  const { container } = render(
    <OfficeFx members={[{ key: "engineer", pose: "thinking" }, { key: "qa", pose: "idle" }]} door={door} />,
  );
  const activities = [...container.querySelectorAll("[data-activity]")].map((el) => el.getAttribute("data-activity"));
  expect(activities).toHaveLength(2);
  expect(activities[0]).toMatch(/^(typing|thinking|writing)$/);
  expect(activities[1]).toBe("rest");
  expect(container.querySelectorAll('[data-screen="lock"]').length).toBe(0); // a free member's painted screens are left alone
});

it("a meeting seats its attendees and dims their cabins, then they return", async () => {
  vi.useFakeTimers();
  const people = FOUR.map((key) => ({ key, pose: "idle" as const }));
  const { container, rerender } = render(<OfficeFx members={people} door={door} meeting={null} />);
  expect(container.querySelectorAll('[data-fx="seated"]').length).toBe(0);
  expect(container.querySelectorAll('[data-figure="desk"]').length).toBe(4);
  rerender(<OfficeFx members={people} door={door} meeting={{ attendees: FOUR, topic: "Weekly sync" }} />);
  expect(container.querySelector('[data-fx="meeting-screen"]')?.textContent).toBe("Weekly sync");
  await act(async () => {
    vi.advanceTimersByTime(700);
  });
  expect(container.querySelectorAll('[data-figure="away"]').length).toBe(4);
  expect(container.querySelectorAll('[data-fx="trail"]').length).toBeGreaterThan(0);
  await act(async () => {
    vi.advanceTimersByTime(1300);
  });
  expect(container.querySelectorAll('[data-fx="seated"]').length).toBe(4);
  expect(container.querySelector('[data-fx="away-dim"]')?.getAttribute("data-away")).toBe("yes");
  rerender(<OfficeFx members={people} door={door} meeting={null} />);
  await act(async () => {
    vi.advanceTimersByTime(2500);
  });
  expect(container.querySelectorAll('[data-fx="seated"]').length).toBe(0);
  expect(container.querySelectorAll('[data-figure="desk"]').length).toBe(4);
  expect(container.querySelector('[data-fx="away-dim"]')?.getAttribute("data-away")).toBe("no");
});

it("only the named attendees go to the meeting", async () => {
  vi.useFakeTimers();
  const people = FOUR.map((key) => ({ key, pose: "idle" as const }));
  const { container } = render(<OfficeFx members={people} door={door} meeting={{ attendees: ["qa"], topic: "" }} />);
  await act(async () => {
    vi.advanceTimersByTime(2000);
  });
  expect(container.querySelectorAll('[data-fx="seated"]').length).toBe(1);
  expect(container.querySelectorAll('[data-figure="desk"]').length).toBe(3);
});

it("speaking turns go to the attendees in order", async () => {
  vi.useFakeTimers();
  const people = FOUR.map((key) => ({ key, pose: "idle" as const }));
  const { container } = render(<OfficeFx members={people} door={door} meeting={{ attendees: FOUR, topic: "" }} />);
  await act(async () => {
    vi.advanceTimersByTime(3000); // seated, and the first turn (2.2 s each) has moved on
  });
  expect(container.querySelectorAll('[data-fx="turn"]').length).toBe(1);
});

it("the stages and what shows in each are consistent", () => {
  expect(stagesFor(true).map(([s]) => s)).toEqual(["leave", "out", "seated"]);
  expect(stagesFor(false).map(([s]) => s)).toEqual(["rise", "back", "arrive", "desk"]);
  expect(showFor("desk")).toMatchObject({ figure: true, patch: false, seated: false });
  expect(showFor("out")).toMatchObject({ figure: false, patch: true, trail: "out" });
  expect(showFor("seated")).toMatchObject({ figure: false, patch: true, seated: true });
  expect(showFor("arrive")).toMatchObject({ figure: true, patch: false });
});

it("with animations off the figures stay at their desks: no layer renders during a meeting", () => {
  setAnimations(false);
  const people = FOUR.map((key) => ({ key, pose: "idle" as const }));
  const { container } = render(<OfficeFx members={people} door={door} meeting={{ attendees: FOUR, topic: "x" }} />);
  expect(container.querySelector("[data-fx]")).toBeNull();
  expect(container.querySelectorAll('[data-mood="still"]')).toHaveLength(5); // the four and the owner
});

it("a working employee also stops to write notes between typing and thinking", async () => {
  vi.useFakeTimers();
  const { container } = render(<OfficeFx members={[{ key: "engineer", pose: "working" }, { key: "qa", pose: "idle" }]} door={door} />);
  expect(container.querySelector('[data-activity="writing"]')).toBeNull();
  const seen = new Set<string>();
  for (let i = 0; i < 60; i += 1) {
    await act(async () => {
      vi.advanceTimersByTime(1000);
    });
    container.querySelectorAll("[data-activity]").forEach((el) => seen.add(el.getAttribute("data-activity") ?? ""));
  }
  expect(seen.has("writing")).toBe(true);
  expect(seen.has("thinking")).toBe(true);
  expect(seen.has("rest")).toBe(true);
});

it("the assistant, seated in the owner's cabin, glows while she works and can join a meeting", async () => {
  vi.useFakeTimers();
  const { container } = render(<OfficeFx members={[{ key: "assistant", pose: "working" }]} door={door} meeting={{ attendees: ["assistant"], topic: "" }} />);
  expect(container.querySelector("[data-glow]")).not.toBeNull();
  await act(async () => {
    vi.advanceTimersByTime(2000);
  });
  expect(container.querySelector('[data-fx="seated"] img')?.getAttribute("src")).toContain("office-assistant.webp");
});

it("the growth officer glows while he works and sits at the meeting table with his portrait", async () => {
  vi.useFakeTimers();
  const { container } = render(<OfficeFx members={[{ key: "growth", pose: "working" }]} door={door} meeting={{ attendees: ["growth"], topic: "" }} />);
  expect(container.querySelector("[data-glow]")).not.toBeNull();
  await act(async () => {
    vi.advanceTimersByTime(2000);
  });
  expect(container.querySelector('[data-fx="seated"] img')?.getAttribute("src")).toContain("office-growth.webp");
});

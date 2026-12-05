import { act, cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { reloadAnimations, setAnimations } from "../../lib/motion";
import { OfficeFx } from "./OfficeFx";
import { showFor, stagesFor } from "./TeamLife";
import { CLIPS } from "./Clips";

// These cover the cut-out figure, which is what plays for anyone without a filmed clip.
const filmed = { ...CLIPS };

vi.mock("../../lib/live", () => ({
  useLive: () => ({ lastEvent: null, refresh: vi.fn(), overview: { name: "X", team: [{ key: "chief", state: "idle" }] } }),
  ALL: "all",
}));

const FOUR = ["engineer", "qa", "manager", "producer"];
const door = { key: "", n: 0 };

beforeEach(() => {
  Object.keys(CLIPS).forEach((k) => delete CLIPS[k]);
  localStorage.clear();
  reloadAnimations();
});
afterEach(() => {
  Object.assign(CLIPS, filmed);
  cleanup();
  vi.useRealTimers();
  localStorage.clear();
  reloadAnimations();
});

it("a working employee types first, then pauses to think (dots), then types again", async () => {
  vi.useFakeTimers();
  const { container } = render(<OfficeFx members={[{ key: "engineer", pose: "working" }]} door={door} />);
  expect(container.querySelector(".fx-hands")).not.toBeNull();
  expect(container.querySelector('[data-fx="thinking"]')).toBeNull();
  await act(async () => {
    vi.advanceTimersByTime(8100);
  });
  expect(container.querySelector(".fx-hands")).toBeNull();
  expect(container.querySelector('[data-fx="thinking"]')).not.toBeNull();
  expect(container.querySelector(".fx-head-up")).not.toBeNull();
  await act(async () => {
    vi.advanceTimersByTime(4100);
  });
  expect(container.querySelector(".fx-hands")).not.toBeNull();
});

it("only the employee at work is on the fast cycle; the other rests", () => {
  const { container } = render(
    <OfficeFx members={[{ key: "engineer", pose: "thinking" }, { key: "qa", pose: "idle" }]} door={door} />,
  );
  expect(container.querySelectorAll(".fx-body-work").length).toBe(1);
  expect(container.querySelectorAll(".fx-rest-body, .fx-lean-back").length).toBe(1);
});

it("a meeting seats its attendees and leaves empty chairs, then the figures return", async () => {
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
  expect(container.querySelector('[data-fx="empty-chair"]')?.getAttribute("data-away")).toBe("yes");
  rerender(<OfficeFx members={people} door={door} meeting={null} />);
  await act(async () => {
    vi.advanceTimersByTime(2500);
  });
  expect(container.querySelectorAll('[data-fx="seated"]').length).toBe(0);
  expect(container.querySelectorAll('[data-figure="desk"]').length).toBe(4);
  expect(container.querySelector('[data-fx="empty-chair"]')?.getAttribute("data-away")).toBe("no");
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
  expect(container.innerHTML).toBe("");
});

it("a working employee also stops to write notes, and a free one drifts between phone, coffee and music", async () => {
  vi.useFakeTimers();
  const { container } = render(<OfficeFx members={[{ key: "engineer", pose: "working" }, { key: "qa", pose: "idle" }]} door={door} />);
  expect(container.querySelector('[data-fx="writing"]')).toBeNull();
  const seen = new Set<string>();
  for (let i = 0; i < 60; i += 1) {
    await act(async () => {
      vi.advanceTimersByTime(1000);
    });
    container.querySelectorAll("[data-fx]").forEach((el) => seen.add(el.getAttribute("data-fx") ?? ""));
  }
  expect(seen.has("writing")).toBe(true);
  expect(seen.has("thinking")).toBe(true);
  expect(seen.has("phone")).toBe(true);
  expect(seen.has("coffee")).toBe(true);
});

it("nobody holds a phone or coffee while at work", () => {
  const { container } = render(<OfficeFx members={[{ key: "engineer", pose: "working" }]} door={door} />);
  expect(container.querySelector('[data-fx="phone"], [data-fx="coffee"], [data-fx="music"]')).toBeNull();
});

it("the whole figure takes a posture for what they are doing, over a clean chair", () => {
  const { container } = render(<OfficeFx members={[{ key: "engineer", pose: "working" }, { key: "qa", pose: "idle" }]} door={door} />);
  const postures = [...container.querySelectorAll("[data-posture]")].map((el) => el.getAttribute("data-posture"));
  expect(postures[0]).toBe("fx-pose-type");
  expect(postures[1]).toMatch(/^fx-pose-(rest|phone|sip|groove)$/);
  expect(container.querySelectorAll('[data-fx="empty-chair"]').length).toBe(2);
});

import { act, cleanup, render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { LiveEvent } from "../../lib/types";
import { OfficeFx } from "./OfficeFx";
import { arc, beamFor } from "./Beams";

vi.mock("../../lib/live", () => ({
  useLive: () => ({ lastEvent: null, refresh: vi.fn(), overview: { name: "X", team: [{ key: "chief", state: "idle" }] } }),
  ALL: "all",
}));

const door = { key: "", n: 0 };
const people = ["engineer", "qa", "manager", "producer"].map((key) => ({ key, pose: "idle" as const }));
const ev = (id: number, type: string, member: string, at = new Date().toISOString()): LiveEvent => ({ id, at, type, member, job_id: "j", project: "", data: {} });

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

it("a hand-off to an employee runs from the core; a finished job runs to the owner's cabin", () => {
  expect(beamFor(ev(1, "task.assigned", "qa"))?.kind).toBe("assign");
  expect(beamFor(ev(2, "agent.completed", "manager"))?.kind).toBe("report");
  expect(beamFor(ev(3, "task.assigned", "chief"))).toBeNull();
  expect(beamFor(ev(4, "task.progress_updated", "qa"))).toBeNull();
  expect(arc([0, 100], [100, 100])).toMatch(/^M0 100 Q50 /);
});

it("draws a beam for a live event and clears it after a few seconds; an old event on load draws nothing", async () => {
  vi.useFakeTimers();
  const old = ev(5, "task.assigned", "qa", new Date(Date.now() - 60_000).toISOString());
  const { container, rerender } = render(<OfficeFx members={people} door={door} signal={old} />);
  expect(container.querySelector('[data-fx="beams"]')).toBeNull();
  rerender(<OfficeFx members={people} door={door} signal={ev(6, "task.assigned", "qa")} />);
  expect(container.querySelector('[data-beam="assign"]')).not.toBeNull();
  rerender(<OfficeFx members={people} door={door} signal={ev(7, "agent.completed", "engineer")} />);
  expect(container.querySelector('[data-beam="report"]')).not.toBeNull();
  await act(async () => {
    vi.advanceTimersByTime(4000);
  });
  expect(container.querySelector('[data-fx="beams"]')).toBeNull();
});

it("shows the owner at his desk or on a coffee break, and not at all when away", () => {
  const { container, rerender } = render(<OfficeFx members={people} door={door} owner={{ state: "desk", name: "Owner" }} />);
  expect(container.querySelector('[data-owner="desk"]')?.textContent).toContain("at work");
  rerender(<OfficeFx members={people} door={door} owner={{ state: "break", name: "Owner" }} />);
  expect(container.querySelector('[data-owner="break"]')?.textContent).toContain("coffee break");
  rerender(<OfficeFx members={people} door={door} owner={{ state: "away", name: "Owner" }} />);
  expect(container.querySelector('[data-fx="owner"]')).toBeNull();
});

it("a filmed person plays the clip for what they are doing and drops the cut-out figure", async () => {
  const { CLIPS } = await import("./Clips");
  CLIPS.engineer = ["working", "free", "thinking"];
  try {
    const { container } = render(<OfficeFx members={[{ key: "engineer", pose: "working" }, { key: "qa", pose: "idle" }]} door={door} />);
    const playing = [...container.querySelectorAll("video[data-clip]")].filter((v) => (v as HTMLElement).style.opacity === "1");
    expect(playing.map((v) => v.getAttribute("data-clip"))).toEqual(["working"]);
    expect(container.querySelectorAll('[data-posture]').length).toBe(1); // only QA, who has no clip, keeps the cut-out
  } finally {
    delete CLIPS.engineer;
  }
});

import { beforeEach, describe, expect, it } from "vitest";
import { CHIPS, byChip, countsOf, inWorkspace, isRead, loadRead, markAll, markOne, pruneRead, saveRead, unreadOf } from "./notify";
import { withZone } from "./deadline";
import { groupBoard, progressOf, timelineOf, verbsFor, workloadOf, workspaceColour } from "./tasks";
import type { BoardJob, BoardMember, FeedItem } from "./workTypes";

const job = (id: string, status: string, extra: Partial<BoardJob> = {}): BoardJob => ({
  id, title: id, brief: "", status, open: !["completed", "failed", "cancelled"].includes(status),
  member: "qa", member_name: "Ananya", initials: "AI", colour: "#5af0aa", project: "ghumr", project_name: "GHUMR",
  priority: "normal", deadline: "", overdue: false, steps: 0, step_budget: 30, attempt: 1, retry_of: "", parent: "",
  depends_on: [], expected_output: "", created_at: "2026-11-28T09:00:00Z", started_at: "", finished_at: "", result: "",
  ...extra,
});

describe("groupBoard", () => {
  it("puts each status in the board's column and stopped work in its own lane", () => {
    const grouped = groupBoard([
      job("a", "created"), job("b", "assigned"), job("c", "in_progress"), job("d", "planning"),
      job("e", "under_review"), job("f", "waiting_approval"), job("g", "waiting_input"), job("h", "completed"),
      job("i", "failed"), job("j", "cancelled"), job("k", "paused"),
    ]);
    const ids = Object.fromEntries(grouped.lanes.map(({ lane, jobs }) => [lane.id, jobs.map((j) => j.id).sort()]));
    expect(ids).toEqual({
      backlog: ["a"], todo: ["b"], progress: ["c", "d"], review: ["e", "f", "g"], done: ["h"],
    });
    expect(grouped.held.map((h) => [h.status, h.jobs.map((j) => j.id)])).toEqual([
      ["paused", ["k"]], ["failed", ["i"]], ["cancelled", ["j"]],
    ]);
    expect(grouped.heldCount).toBe(3);
  });

  it("orders a column urgent first, then by deadline", () => {
    const grouped = groupBoard([
      job("low", "assigned", { priority: "low" }),
      job("late", "assigned", { priority: "high", deadline: "2026-12-05T00:00:00Z" }),
      job("soon", "assigned", { priority: "high", deadline: "2026-11-30T00:00:00Z" }),
      job("now", "assigned", { priority: "urgent" }),
    ]);
    expect(grouped.lanes[1].jobs.map((j) => j.id)).toEqual(["now", "soon", "late", "low"]);
  });

  it("lists the newest finished work first in Completed", () => {
    const grouped = groupBoard([
      job("old", "completed", { finished_at: "2026-11-01T00:00:00Z" }),
      job("new", "completed", { finished_at: "2026-11-27T00:00:00Z" }),
    ]);
    expect(grouped.lanes[4].jobs.map((j) => j.id)).toEqual(["new", "old"]);
  });
});

describe("card state", () => {
  it("measures progress as steps out of the step budget", () => {
    expect(progressOf(job("x", "in_progress", { steps: 15 }))).toBe(50);
    expect(progressOf(job("x", "in_progress", { steps: 99 }))).toBe(95);
    expect(progressOf(job("x", "assigned"))).toBe(0);
    expect(progressOf(job("x", "completed"))).toBe(100);
    expect(progressOf(job("x", "in_progress", { steps: 3, step_budget: 0 }))).toBe(0);
  });

  it("offers only the controls the team accepts", () => {
    expect(verbsFor(job("x", "in_progress"))).toEqual(["pause", "cancel"]);
    expect(verbsFor(job("x", "paused"))).toEqual(["resume", "cancel"]);
    expect(verbsFor(job("x", "failed"))).toEqual(["retry"]);
    expect(verbsFor(job("x", "completed"))).toEqual([]);
  });

  it("gives a workspace the same colour every time", () => {
    expect(workspaceColour("ghumr")).toBe(workspaceColour("ghumr"));
    expect(workspaceColour("naxova")).toBe(workspaceColour("naxova"));
    expect(workspaceColour("ghumr")).not.toBe(workspaceColour("bazaar"));
  });
});

describe("workload and timeline", () => {
  const members: BoardMember[] = [
    { key: "qa", name: "Ananya", title: "QA", initials: "AI", colour: "#fff", workspaces: ["ghumr"] },
    { key: "engineer", name: "Dev", title: "Dev", initials: "DM", colour: "#fff", workspaces: ["ghumr"] },
  ];

  it("counts open work per employee and flags what is late or urgent", () => {
    const loads = workloadOf(
      [job("a", "assigned", { overdue: true }), job("b", "paused", { priority: "urgent" }), job("c", "completed")],
      members,
    );
    expect(loads[0]).toMatchObject({ open: 2, overdue: 1, urgent: 1 });
    expect(loads[0].counts).toMatchObject({ todo: 1, paused: 1, done: 0 });
    expect(loads[1].open).toBe(0);
  });

  it("places each bar between its start and its end and marks the deadline", () => {
    const { bars } = timelineOf(
      [
        job("a", "completed", { started_at: "2026-11-28T00:00:00Z", finished_at: "2026-11-28T06:00:00Z" }),
        job("b", "in_progress", { started_at: "2026-11-28T06:00:00Z", deadline: "2026-11-28T12:00:00Z" }),
      ],
      "2026-11-28T12:00:00Z",
    );
    expect(bars[0].left).toBe(0);
    expect(bars[0].width).toBeCloseTo(50);
    expect(bars[1].left).toBeCloseTo(50);
    expect(bars[1].due).toBeCloseTo(100);
  });

  it("says so when there is nothing to plot", () => {
    expect(timelineOf([], "2026-11-28T12:00:00Z").bars).toEqual([]);
  });
});

const item = (id: number, categories: string[], project = "ghumr"): FeedItem => ({
  id, at: "2026-11-28T09:00:00Z", type: "task.created", member: "qa", job_id: "j", project, data: {},
  categories, workspace: project, member_name: "Ananya",
});

describe("notification chips", () => {
  const items = [item(1, ["tasks"]), item(2, ["approvals"]), item(3, ["tasks", "development"]), item(4, ["system"], "")];

  it("shows everything under All and only the matching group under a chip", () => {
    expect(byChip(items, "all")).toHaveLength(4);
    expect(byChip(items, "approvals").map((i) => i.id)).toEqual([2]);
    expect(byChip(items, "development").map((i) => i.id)).toEqual([3]);
    expect(byChip(items, "videos")).toEqual([]);
  });

  it("counts each chip, with a chip for every group the server sends", () => {
    expect(countsOf(items)).toMatchObject({ all: 4, tasks: 2, approvals: 1, development: 1, system: 1, videos: 0 });
    expect(CHIPS.map(([id]) => id)).toEqual(["all", "tasks", "approvals", "development", "marketing", "videos", "alarms", "system"]);
  });

  it("keeps workspace-less events visible under any workspace selection", () => {
    expect(inWorkspace(item(1, [], "bazaar"), "ghumr")).toBe(false);
    expect(inWorkspace(item(1, [], ""), "ghumr")).toBe(true);
    expect(inWorkspace(item(1, [], "bazaar"), "all")).toBe(true);
  });
});

describe("read state", () => {
  beforeEach(() => window.localStorage.clear());

  it("marks one entry, then everything up to the newest", () => {
    const items = [item(1, []), item(2, []), item(3, [])];
    let state = markOne({ upTo: 0, ids: [] }, 2);
    expect(isRead(state, 2)).toBe(true);
    expect(unreadOf(state, items)).toBe(2);
    state = markAll(state, items);
    expect(unreadOf(state, items)).toBe(0);
    expect(isRead(state, 4)).toBe(false);
  });

  it("is remembered by this browser and survives bad stored data", () => {
    saveRead({ upTo: 5, ids: [7] });
    expect(loadRead()).toEqual({ upTo: 5, ids: [7] });
    window.localStorage.setItem("ui.notifications.read", "{nonsense");
    expect(loadRead()).toEqual({ upTo: 0, ids: [] });
  });
});

describe("marking all read", () => {
  it("marks only the entries on screen, never another workspace's older ones", () => {
    const ghumr = [item(5, [], "ghumr"), item(7, [], "ghumr")];
    const bazaar = item(2, [], "bazaar");
    const state = markAll({ upTo: 0, ids: [] }, ghumr);
    expect(unreadOf(state, [...ghumr, bazaar])).toBe(1);
    expect(isRead(state, 2)).toBe(false);
  });

  it("drops ids older than anything the feed still lists, and keeps the rest", () => {
    expect(pruneRead({ upTo: 0, ids: [1, 5, 9] }, 5).ids).toEqual([5, 9]);
  });
});

describe("withZone", () => {
  it("reads a wall-clock deadline in the configured zone, with its offset", () => {
    expect(withZone("2026-11-29T10:00", "Asia/Kolkata")).toBe("2026-11-29T10:00:00+05:30");
    expect(withZone("2026-07-01T09:30", "America/New_York")).toBe("2026-07-01T09:30:00-04:00");
    expect(withZone("2026-01-01T09:30", "America/New_York")).toBe("2026-01-01T09:30:00-05:00");
    expect(withZone("2026-11-29T10:00", "UTC")).toBe("2026-11-29T10:00:00+00:00");
  });

  it("leaves an empty, odd or zone-less value for the server to judge", () => {
    expect(withZone("", "Asia/Kolkata")).toBe("");
    expect(withZone("tomorrow", "Asia/Kolkata")).toBe("tomorrow");
    expect(withZone("2026-11-29T10:00", "Not/AZone")).toBe("2026-11-29T10:00");
  });
});

describe("timeline deadlines", () => {
  it("keeps a deadline that is earlier than the start on the axis", () => {
    const { bars } = timelineOf(
      [job("a", "in_progress", { started_at: "2026-11-28T06:00:00Z", deadline: "2026-11-27T06:00:00Z" })],
      "2026-11-28T12:00:00Z",
    );
    expect(bars[0].due).toBe(0);
    expect(bars[0].left).toBeGreaterThan(0);
  });
});

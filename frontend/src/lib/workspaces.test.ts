import { expect, it } from "vitest";
import {
  businessOnly, changeCue, colourOf, daysIn, isPersonalSelection, itemsFor, rangeFor, selectorOptions, socialScope, step, verbsFor,
} from "./workspaces";
import { workspaceColour } from "./tasks";
import type { CalendarItem, SocialWorkspace } from "./workspaceTypes";

const cal = (workspace: string, kind: CalendarItem["kind"] = "post"): CalendarItem => ({
  id: `${kind}:${workspace}`, kind, title: workspace, detail: "", day: "2026-11-30", at: null, workspace, workspace_name: workspace, status: "",
});

const space = (key: string): SocialWorkspace => ({
  key, name: key, site: "", division: "business", accounts: [], campaigns: [], planned: [], posts: [], videos: [], captions: [],
  counts: { planned: 0, created: 0, waiting_approval: 0, published: 0 },
});

it("filters calendar items to one workspace, and keeps unowned ones only under all", () => {
  const items = [cal("ghumr"), cal("etu", "reel"), cal("", "trigger")];
  expect(itemsFor(items, "all")).toHaveLength(3);
  expect(itemsFor(items, "etu").map((i) => i.kind)).toEqual(["reel"]);
  expect(itemsFor(items, "ghumr")).toHaveLength(1);
  expect(itemsFor(items, "railzy")).toEqual([]);
});

it("keeps the two modules apart", () => {
  const spaces = [
    { key: "ghumr", division: "business" },
    { key: "etu", division: "personal" },
  ];
  expect(businessOnly(spaces).map((s) => s.key)).toEqual(["ghumr"]);
  expect(isPersonalSelection(spaces, "etu")).toBe(true);
  expect(isPersonalSelection(spaces, "ghumr")).toBe(false);
  // The selector names a business workspace: just that one. Otherwise every business workspace.
  const business = [space("ghumr"), space("bazaar"), space("railzy")];
  expect(socialScope(business, "bazaar").map((s) => s.key)).toEqual(["bazaar"]);
  expect(socialScope(business, "all")).toHaveLength(3);
  expect(socialScope(business, "etu").map((s) => s.key)).toEqual(["ghumr", "bazaar", "railzy"]);
  // Even if a personal workspace slipped into the list, it would not be shown.
  const leaked = [...business, { ...space("etu"), division: "personal" as unknown as "business" }];
  expect(socialScope(leaked, "etu").map((s) => s.key)).not.toContain("etu");
});

it("takes the selector's list from the server, falling back to the overview", () => {
  const fallback = [{ key: "ghumr", name: "GHUMR" }];
  expect(selectorOptions(undefined, fallback)).toEqual(fallback);
  expect(selectorOptions([], fallback)).toEqual(fallback);
  expect(selectorOptions([{ key: "etu", name: "Explore The Unmapped" }], fallback)[0].key).toBe("etu");
});

it("offers the controls each job state allows", () => {
  expect(verbsFor({ status: "in_progress", open: true })).toEqual(["pause", "cancel"]);
  expect(verbsFor({ status: "paused", open: true })).toEqual(["resume", "cancel"]);
  expect(verbsFor({ status: "failed", open: false })).toEqual(["retry"]);
  expect(verbsFor({ status: "completed", open: false })).toEqual([]);
  // The job engine: a job waiting on approval can only be cancelled.
  expect(verbsFor({ status: "waiting_approval", open: true })).toEqual(["cancel"]);
});

it("has one colour map for every page", () => {
  expect(colourOf("bazaar")).toBe("#FFB547");
  expect(colourOf("railzy")).toBe("#20D98A");
  expect(workspaceColour("bazaar")).toBe(colourOf("bazaar"));
  expect(workspaceColour("etu")).toBe("#895CFF");
});

it("refetches only on events that change what the pages show", () => {
  expect(changeCue({ id: 5, type: "task.completed" })).toBe(5);
  expect(changeCue({ id: 6, type: "task.progress_updated" })).toBeNull();
  expect(changeCue({ id: 7, type: "agent.status_changed" })).toBeNull();
  expect(changeCue({ id: 8, type: "project.memory_added" }, ["project.memory_added"])).toBe(8);
  expect(changeCue(null)).toBeNull();
});

it("works out the calendar ranges and steps", () => {
  expect(rangeFor("day", "2026-11-28")).toEqual({ from: "2026-11-28", to: "2026-11-28" });
  expect(rangeFor("week", "2026-11-28")).toEqual({ from: "2026-11-23", to: "2026-11-29" });
  // A month grid runs Monday to Sunday around the month.
  expect(rangeFor("month", "2026-11-15")).toEqual({ from: "2026-10-26", to: "2026-12-06" });
  expect(daysIn("2026-10-26", "2026-12-06")).toHaveLength(42);
  expect(step("month", "2026-12-15", 1)).toBe("2027-01-01");
  expect(step("month", "2026-01-15", -1)).toBe("2025-12-01");
  expect(step("week", "2026-11-28", 1)).toBe("2026-12-05");
  expect(step("day", "2026-12-31", 1)).toBe("2027-01-01");
});

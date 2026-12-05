import { expect, it } from "vitest";
import { draftOf, emptyDraft, inZone, payloadOf, problem, toggleDay } from "./alarms";
import type { AlarmView } from "./alarms";
import { axis, goalTree, linePath, pointsOf, rangeOf, slicesOf, wholePercents } from "./reports";
import type { GoalRow } from "./reports";
import { blankScene, emptyWizard, firstProblem, moveScene, payloadOf as videoPayload, stepProblem, totalSeconds } from "./studio";

// --- alarms ---

const NOW = new Date("2026-11-28T14:30:00Z"); // 20:00 in Asia/Kolkata

it("tells the date and time as they are in the alarm's own zone", () => {
  expect(inZone("Asia/Kolkata", NOW)).toEqual({ date: "2026-11-28", time: "20:00" });
  expect(inZone("UTC", NOW)).toEqual({ date: "2026-11-28", time: "14:30" });
});

it("refuses a one-time alarm whose time has passed, in the alarm's zone", () => {
  const draft = { ...emptyDraft(), title: "Review", date: "2026-11-28", time: "19:59" };
  expect(problem(draft, "Asia/Kolkata", NOW)).toMatch(/already passed/);
  expect(problem({ ...draft, time: "20:01" }, "Asia/Kolkata", NOW)).toBe("");
  // The same wall time is still ahead in UTC, where it is only 14:30.
  expect(problem({ ...draft, time: "19:59" }, "UTC", NOW)).toBe("");
});

it("checks the fields that belong to the chosen schedule", () => {
  const base = { ...emptyDraft(), title: "Gym", time: "07:00" };
  expect(problem({ ...base, title: " " }, "UTC", NOW)).toMatch(/title/);
  expect(problem({ ...base, schedule: "once", date: "" }, "UTC", NOW)).toMatch(/date/);
  expect(problem({ ...base, schedule: "weekly", days: [] }, "UTC", NOW)).toMatch(/day of the week/);
  expect(problem({ ...base, schedule: "monthly", month_day: "32" }, "UTC", NOW)).toMatch(/between 1 and 31/);
  expect(problem({ ...base, schedule: "monthly", month_day: "31" }, "UTC", NOW)).toBe("");
  expect(problem({ ...base, schedule: "daily" }, "UTC", NOW)).toBe("");
});

it("sends only what the chosen schedule uses", () => {
  const base = { ...emptyDraft(), title: " Gym ", time: "07:00", date: "2026-12-01", days: [4, 2], month_day: "15" };
  expect(payloadOf({ ...base, schedule: "once" })).toMatchObject({ schedule: "once", date: "2026-12-01", title: "Gym" });
  expect(payloadOf({ ...base, schedule: "once" })).not.toHaveProperty("days");
  expect(payloadOf({ ...base, schedule: "weekly" })).toMatchObject({ days: [2, 4] });
  expect(payloadOf({ ...base, schedule: "monthly" })).toMatchObject({ month_day: 15 });
  const daily = payloadOf({ ...base, schedule: "daily" });
  expect(daily).not.toHaveProperty("date");
  expect(daily).not.toHaveProperty("month_day");
});

it("toggles a weekday and keeps them in order", () => {
  expect(toggleDay([0, 4], 2)).toEqual([0, 2, 4]);
  expect(toggleDay([0, 2, 4], 2)).toEqual([0, 4]);
});

it("turns an alarm back into a draft, leaving the message blank when it only repeats the title", () => {
  const alarm = {
    title: "Morning", body: "Morning", channel: "beep", critical: true, enabled: false, kind: "alarm",
    schedule: { type: "monthly", time: "06:30", date: "", days: [0, 1, 2, 3, 4, 5, 6], month_day: 31 },
  } as unknown as AlarmView;
  expect(draftOf(alarm)).toMatchObject({ body: "", schedule: "monthly", month_day: "31", channel: "beep", critical: true, enabled: false });
});

// --- reports ---

it("only offers the three ranges and falls back to thirty days", () => {
  expect(rangeOf("7")).toBe(7);
  expect(rangeOf("90")).toBe(90);
  expect(rangeOf("45")).toBe(30);
  expect(rangeOf(null)).toBe(30);
});

it("draws a whole-number axis that always reaches the highest value", () => {
  expect(axis(0)).toEqual({ max: 1, ticks: [0, 1] });
  expect(axis(3)).toEqual({ max: 3, ticks: [0, 1, 2, 3] });
  const big = axis(10);
  expect(big.max).toBeGreaterThanOrEqual(10);
  expect(big.ticks.every(Number.isInteger)).toBe(true);
});

it("places points inside the plot, a single point in the middle", () => {
  const points = pointsOf([0, 2, 4], 4);
  expect(points[0].x).toBeLessThan(points[2].x);
  expect(points[2].y).toBeLessThan(points[0].y); // higher value, higher on the page
  expect(pointsOf([3], 4)).toHaveLength(1);
  expect(linePath(points).startsWith("M")).toBe(true);
});

it("makes donut slices that add up to the whole circle and leave out zeros", () => {
  const slices = slicesOf([
    { key: "a", name: "A", completed: 3 },
    { key: "b", name: "B", completed: 0 },
    { key: "c", name: "C", completed: 1 },
  ]);
  expect(slices.map((s) => s.key)).toEqual(["a", "c"]);
  expect(slices.map((s) => s.percent)).toEqual([75, 25]);
  expect(slices[0].length + slices[1].length).toBeCloseTo(1);
  expect(slices[1].start).toBeCloseTo(0.75);
  expect(slicesOf([])).toEqual([]);
});

it("lists goals as a tree, a child under its parent", () => {
  const goal = (key: string, parent = "") => ({ key, name: key, parent }) as GoalRow;
  const rows = goalTree([goal("child", "root"), goal("root"), goal("orphan", "gone")]);
  expect(rows.map((r) => [r.goal.key, r.depth])).toEqual([["root", 0], ["child", 1], ["orphan", 0]]);
});

// --- the video wizard ---

it("holds the wizard on a step until it can go on", () => {
  const w = emptyWizard("");
  expect(stepProblem(0, w)).toMatch(/workspace/);
  expect(stepProblem(0, { ...w, project: "ghumr" })).toMatch(/product/);
  expect(stepProblem(0, { ...w, project: "ghumr", productUrl: "https://x/product/a" })).toBe("");
  expect(stepProblem(1, w)).toMatch(/Scene 1 needs a caption/);
  expect(stepProblem(1, { ...w, scenes: [{ ...blankScene(1), caption: "Soft", seconds: "99" }] })).toMatch(/1 and 15/);
  expect(firstProblem({ ...w, project: "ghumr", productUrl: "u", scenes: [{ ...blankScene(1), caption: "Soft" }] })).toBe("");
});

it("moves scenes and adds up the seconds", () => {
  const a = { ...blankScene(1), caption: "a", seconds: "2" };
  const b = { ...blankScene(2), caption: "b", seconds: "4" };
  expect(moveScene([a, b], 1, -1).map((s) => s.caption)).toEqual(["b", "a"]);
  expect(moveScene([a, b], 0, -1)).toEqual([a, b]);
  expect(totalSeconds([a, b])).toBe(6);
});

it("sends the title, scenes as numbers and the voiceover to the server", () => {
  const w = {
    ...emptyWizard("ghumr"), productUrl: "https://ghumr.in/product/x", productTitle: "Kurta",
    scenes: [{ ...blankScene(1), caption: " Soft ", seconds: "3", prompt: "turns" }], voiceover: " Hello ",
  };
  expect(videoPayload(w)).toEqual({
    project: "ghumr", product_url: "https://ghumr.in/product/x", title: "Kurta", concept: "",
    scenes: [{ caption: "Soft", seconds: 3, prompt: "turns" }], voiceover: "Hello", end_card: "",
  });
});

it("rounds donut percentages so they always total 100", () => {
  expect(wholePercents([1, 1, 1])).toEqual([34, 33, 33]);
  expect(wholePercents([1, 1, 1, 1, 1, 1, 1]).reduce((a, b) => a + b, 0)).toBe(100);
  expect(wholePercents([2, 1]).reduce((a, b) => a + b, 0)).toBe(100);
  expect(wholePercents([0, 0])).toEqual([0, 0]);
  const thirds = slicesOf([{ key: "a", name: "A", completed: 1 }, { key: "b", name: "B", completed: 1 }, { key: "c", name: "C", completed: 1 }]);
  expect(thirds.reduce((sum, s) => sum + s.percent, 0)).toBe(100);
});

it("caps a video at 90 seconds in all", () => {
  const scene = (n: number) => ({ ...blankScene(n), caption: `s${n}`, seconds: "15" });
  const w = { ...emptyWizard("ghumr"), productUrl: "u", scenes: [1, 2, 3, 4, 5, 6, 7].map(scene) };
  expect(stepProblem(1, w)).toMatch(/90/);
  expect(stepProblem(1, { ...w, scenes: w.scenes.slice(0, 6) })).toBe("");
});

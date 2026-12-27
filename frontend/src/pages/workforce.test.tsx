import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { POSE_COLOUR, poseOf, statusWord } from "../lib/office";
import { LANES, canReassign, verificationWord } from "../lib/tasks";
import type { Board, BoardJob, TeamCardData, TeamData } from "../lib/workTypes";
import { TaskManager } from "./TaskManager";
import { Team } from "./Team";

let live: { project: string; overview: { last_event_id: number; zone: string } | null; lastEvent: null; refresh: () => void };
vi.mock("../lib/live", () => ({ useLive: () => live, ALL: "all" }));

const job = (id: string, status: string, extra: Partial<BoardJob> = {}): BoardJob => ({
  id, title: `Task ${id}`, brief: "", status, open: !["completed", "verified", "failed", "cancelled"].includes(status),
  member: "engineer", member_name: "Kiara Malhotra", initials: "DM", colour: "#7cc4ff", project: "ghumr", project_name: "GHUMR",
  priority: "normal", deadline: "", overdue: false, steps: 2, step_budget: 30, attempt: 1, retry_of: "", parent: "",
  depends_on: [], expected_output: "", created_at: "2026-12-06T09:00:00Z", started_at: "", finished_at: "", result: "",
  ...extra,
});

const card = (key: string, name: string, title: string, extra: Partial<TeamCardData> = {}): TeamCardData => ({
  key, name, title, colour: "#5af0aa", initials: name.slice(0, 2).toUpperCase(), photo: "", state: "idle", doing: "",
  workspaces: [], current: null, done: 0, failed: 0, open: 0, success_rate: null, tokens_today: 0, cost_today: 0,
  enabled: true, ...extra,
});

const team: TeamData = {
  online: true,
  members: [
    card("engineer", "Kiara Malhotra", "CTO"),
    card("manager", "Meera Kapoor", "Social Media & Content Manager"),
    card("producer", "Zoya Mirza", "Video Editor"),
  ],
};

const board = (jobs: BoardJob[]): Board => ({
  project: "all",
  projects: [{ key: "ghumr", name: "GHUMR" }],
  members: [{ key: "engineer", name: "Kiara Malhotra", title: "CTO", initials: "DM", colour: "#7cc4ff", workspaces: ["ghumr"] }],
  jobs, finished_total: 0, finished_shown: 0, now: "2026-12-06T10:00:00Z", zone: "Asia/Kolkata",
});

let calls: { method: string; url: string; body: unknown }[];
let answer: (url: string, method: string) => { status: number; body: unknown } | null;

beforeEach(() => {
  live = { project: "all", overview: { last_event_id: 1, zone: "Asia/Kolkata" }, lastEvent: null, refresh: vi.fn() };
  calls = [];
  answer = () => null;
  vi.stubGlobal("confirm", vi.fn(() => true));
  vi.stubGlobal("prompt", vi.fn(() => "on leave"));
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    const out = answer(url, method) ?? { status: 200, body: url === "/api/team" ? team : {} };
    return { ok: out.status < 400, status: out.status, json: async () => out.body };
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("switches an employee off from their card, with the reason, through the guarded endpoint", async () => {
  answer = (_url, method) => (method === "POST" ? { status: 200, body: { ok: true, enabled: false, message: "Zoya Mirza is switched off: no new work reaches them." } } : null);
  render(<MemoryRouter initialEntries={["/team"]}><Team /></MemoryRouter>);
  const toggle = await screen.findByRole("switch", { name: /Zoya on/ });
  expect(toggle.getAttribute("aria-checked")).toBe("true");
  fireEvent.click(toggle);
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/api/team/producer/enabled")).toBe(true));
  const sent = calls.find((c) => c.method === "POST");
  expect(sent?.body).toEqual({ enabled: false, reason: "on leave" });
  expect((await screen.findByRole("status")).textContent).toContain("switched off");
});

it("shows a switched-off employee as off, and switching them on needs no confirmation", async () => {
  const off: TeamData = { online: true, members: [card("producer", "Zoya Mirza", "Video Editor", { enabled: false, state: "paused", disabled_reason: "on leave" })] };
  answer = (url, method) => (url === "/api/team" && method === "GET" ? { status: 200, body: off } : null);
  render(<MemoryRouter initialEntries={["/team"]}><Team /></MemoryRouter>);
  const toggle = await screen.findByRole("switch", { name: /Zoya off/ });
  expect(toggle.getAttribute("aria-checked")).toBe("false");
  expect(screen.getByText("Paused")).toBeTruthy();
  expect(screen.getByText(/Switched off: on leave/)).toBeTruthy();
  fireEvent.click(toggle);
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ enabled: true, reason: "" }));
  expect(window.confirm).not.toHaveBeenCalled();
});

it("reassigns a failed task to someone else from its card", async () => {
  answer = (url, method) => {
    if (url.startsWith("/api/tasks/board")) return { status: 200, body: board([job("f", "failed"), job("r", "in_progress")]) };
    if (method === "POST") return { status: 200, body: { ok: true, message: "Moved to Meera Kapoor as task g." } };
    return null;
  };
  render(<MemoryRouter initialEntries={["/tasks"]}><TaskManager /></MemoryRouter>);
  const failed = await screen.findByRole("button", { name: "Open Task f" });
  const running = await screen.findByRole("button", { name: "Open Task r" });
  expect(within(running).queryByRole("button", { name: "Reassign" })).toBeNull();
  fireEvent.click(within(failed).getByRole("button", { name: "Reassign" }));
  const pick = await within(failed).findByRole("combobox", { name: "Reassign Task f to" });
  await waitFor(() => expect(within(pick).getByRole("option", { name: /Meera Kapoor/ })).toBeTruthy());
  expect(within(pick).queryByRole("option", { name: /Kiara Malhotra/ })).toBeNull();
  fireEvent.change(pick, { target: { value: "manager" } });
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/api/team/jobs/f/reassign")).toBe(true));
  expect(calls.find((c) => c.method === "POST")?.body).toEqual({ member: "manager" });
  expect((await screen.findByRole("status")).textContent).toContain("Moved to Meera Kapoor");
});

it("maps the new presence states to their own poses and colours, and the new task statuses to lanes", () => {
  expect(poseOf({ state: "reviewing" })).toBe("reviewing");
  expect(poseOf({ state: "paused" })).toBe("paused");
  expect(poseOf({ state: "error" })).toBe("error");
  expect(new Set([POSE_COLOUR.reviewing, POSE_COLOUR.paused, POSE_COLOUR.error, POSE_COLOUR.idle]).size).toBe(4);
  expect(statusWord("qa", "reviewing").word).toBe("REVIEWING");
  expect(statusWord("producer", "paused").word).toBe("PAUSED");
  expect(LANES.find((l) => l.id === "done")?.statuses).toContain("verified");
  expect(LANES.find((l) => l.id === "progress")?.statuses).toContain("awaiting_service");
  expect(canReassign({ status: "failed" })).toBe(true);
  expect(canReassign({ status: "in_progress" })).toBe(false);
  expect(verificationWord({ verification: "failed_qa" })).toBe("QA failed");
});

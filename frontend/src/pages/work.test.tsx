import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { PORTRAITS } from "../lib/office";
import type { Board, BoardJob, Feed, FeedItem, SettingsSummary, TeamData } from "../lib/workTypes";
import { CommandBar } from "../components/CommandBar";
import { Notifications } from "./Notifications";
import { Settings } from "./Settings";
import { TaskManager } from "./TaskManager";
import { TodayPlan } from "./TodayPlan";
import { Team } from "./Team";

let live: { project: string; overview: { last_event_id: number; zone: string } | null; lastEvent: null; refresh: () => void };
vi.mock("../lib/live", () => ({ useLive: () => live, ALL: "all" }));

const job = (id: string, status: string, extra: Partial<BoardJob> = {}): BoardJob => ({
  id, title: `Task ${id}`, brief: "", status, open: !["completed", "failed", "cancelled"].includes(status),
  member: "qa", member_name: "Ananya Iyer", initials: "AI", colour: "#5af0aa", project: "railzy", project_name: "Railzy",
  priority: "high", deadline: "", overdue: false, steps: 6, step_budget: 30, attempt: 1, retry_of: "", parent: "",
  depends_on: [], expected_output: "", created_at: "2026-11-28T09:00:00Z", started_at: "", finished_at: "", result: "",
  ...extra,
});

const board = (jobs: BoardJob[]): Board => ({
  project: "all",
  projects: [{ key: "railzy", name: "Railzy" }],
  members: [{ key: "qa", name: "Ananya Iyer", title: "QA Manager", initials: "AI", colour: "#5af0aa", workspaces: ["railzy"] }],
  jobs, finished_total: 0, finished_shown: 0, now: "2026-11-28T10:00:00Z", zone: "Asia/Kolkata",
});

let calls: { method: string; url: string; body: unknown }[];
let answer: (url: string, method: string) => { status: number; body: unknown } | null;
let current: Board;

beforeEach(() => {
  live = { project: "all", overview: { last_event_id: 1, zone: "Asia/Kolkata" }, lastEvent: null, refresh: vi.fn() };
  calls = [];
  answer = () => null;
  current = board([job("a", "in_progress"), job("b", "assigned"), job("c", "paused")]);
  vi.stubGlobal("confirm", vi.fn(() => true));
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    const custom = answer(url, method);
    const out = custom ?? { status: 200, body: url.startsWith("/api/tasks/board") ? current : {} };
    return { ok: out.status < 400, status: out.status, json: async () => out.body };
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.localStorage.clear(); });

const at = (path: string) => (
  <MemoryRouter initialEntries={[path]}><TaskManager /></MemoryRouter>
);

it("lays jobs out in the board's columns with the stopped ones in their own lane", async () => {
  render(at("/tasks"));
  const progress = await screen.findByRole("region", { name: "In Progress" });
  expect(within(progress).getByText("Task a")).toBeTruthy();
  expect(within(screen.getByRole("region", { name: "To Do" })).getByText("Task b")).toBeTruthy();
  expect(within(screen.getByRole("region", { name: "Paused, failed and cancelled" })).getByText("Task c")).toBeTruthy();
  expect(screen.getByText("In Progress").textContent).toContain("(1)");
});

it("reads only the selected workspace's board", async () => {
  live.project = "ghumr";
  render(at("/tasks"));
  await screen.findByRole("region", { name: "To Do" });
  expect(calls.some((c) => c.url === "/api/tasks/board?project=ghumr")).toBe(true);
});

it("pauses a card through the guarded job endpoint and shows a refusal as a message", async () => {
  render(at("/tasks"));
  const card = await screen.findByRole("button", { name: "Open Task a" });
  fireEvent.click(within(card).getByRole("button", { name: "Pause" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/api/jobs/a/pause")).toBe(true));

  answer = (_url, method) => (method === "POST" ? { status: 400, body: { ok: false, message: "job b is already paused" } } : null);
  const other = await screen.findByRole("button", { name: "Open Task b" });
  fireEvent.click(within(other).getByRole("button", { name: "Pause" }));
  expect((await screen.findByRole("alert")).textContent).toContain("already paused");
});

it("keeps the new-task form filled and shows the server's refusal under it", async () => {
  answer = (url, method) =>
    method === "POST" && url === "/api/tasks"
      ? { status: 400, body: { ok: false, message: "Ananya Iyer (QA Manager) does not work on etu" } }
      : null;
  render(at("/tasks?new=1"));
  fireEvent.change(await screen.findByPlaceholderText("What needs doing"), { target: { value: "Plan vlog" } });
  fireEvent.change(screen.getByDisplayValue("Choose an employee"), { target: { value: "qa" } });
  fireEvent.click(screen.getByRole("button", { name: "Create task" }));
  expect((await screen.findByRole("alert")).textContent).toContain("does not work on etu");
  expect((screen.getByPlaceholderText("What needs doing") as HTMLInputElement).value).toBe("Plan vlog");
  const sent = calls.find((c) => c.method === "POST" && c.url === "/api/tasks");
  expect(sent?.body).toMatchObject({ title: "Plan vlog", member: "qa", priority: "normal" });
});

it("clears the form and closes it once the task is created", async () => {
  answer = (url, method) =>
    method === "POST" && url === "/api/tasks" ? { status: 200, body: { ok: true, job: "z", message: "Task created: Fix" } } : null;
  render(at("/tasks?new=1"));
  fireEvent.change(await screen.findByPlaceholderText("What needs doing"), { target: { value: "Fix" } });
  fireEvent.change(screen.getByDisplayValue("Choose an employee"), { target: { value: "qa" } });
  fireEvent.click(screen.getByRole("button", { name: "Create task" }));
  expect((await screen.findByRole("status")).textContent).toContain("Task created");
  await waitFor(() => expect(screen.queryByPlaceholderText("What needs doing")).toBeNull());
});

it("shows the other views from the same board", async () => {
  render(at("/tasks?tab=list"));
  expect(await screen.findByText("Every task")).toBeTruthy();
  cleanup();
  render(at("/tasks?tab=workload"));
  expect(await screen.findByText("Ananya Iyer")).toBeTruthy();
  cleanup();
  render(at("/tasks?tab=timeline"));
  expect(await screen.findByText("Timeline")).toBeTruthy();
});

// --- Team ---------------------------------------------------------------------------------------

it("shows one card per employee with their counts, the designed portrait, and initials when that art cannot load", async () => {
  const data: TeamData = {
    online: true,
    members: [{
      key: "qa", name: "Ananya Iyer", title: "QA Manager", colour: "#5af0aa", initials: "AI", photo: "", state: "working",
      doing: "", workspaces: [{ key: "ghumr", name: "GHUMR" }], current: job("a", "in_progress"), done: 8, failed: 2,
      open: 1, success_rate: 80, tokens_today: 1000, cost_today: 0.25,
    }],
  };
  answer = (url) => (url === "/api/team" ? { status: 200, body: data } : null);
  render(<MemoryRouter initialEntries={["/team"]}><Team /></MemoryRouter>);
  expect(await screen.findByText("Ananya")).toBeTruthy();
  expect(screen.getByText("Efficiency 80%")).toBeTruthy();
  expect(screen.getByText("1 Active Task")).toBeTruthy();
  const portrait = screen.getByAltText("Ananya Iyer");
  expect(portrait.getAttribute("src")).toBe(`/assets/studio/design/team-qa.webp?v=${PORTRAITS}`);
  fireEvent.error(portrait);
  expect(await screen.findByText("AI")).toBeTruthy();
});

// --- Notifications ------------------------------------------------------------------------------

const feedItem = (id: number, type: string, categories: string[]): FeedItem => ({
  id, at: "2026-11-28T09:00:00Z", type, member: "qa", job_id: "j", project: "railzy", data: { title: `thing ${id}` },
  categories, workspace: "Railzy", member_name: "Ananya Iyer",
});

it("filters the feed by chip and remembers what was read in this browser", async () => {
  const feed: Feed = {
    items: [feedItem(3, "approval.requested", ["approvals"]), feedItem(2, "task.completed", ["tasks"]), feedItem(1, "task.created", ["tasks"])],
    last_id: 3, categories: [], zone: "Asia/Kolkata",
    policy: { daily_budget: 12, quiet_hours: "23:45-05:45", blackouts: [], keys: {} },
    today: { delivered: 2, held: 0, batched: 0, duplicates: 0, failed: 0, still_held: 0 },
  };
  answer = (url) => (url.startsWith("/api/notifications") ? { status: 200, body: feed } : null);
  render(<MemoryRouter><Notifications /></MemoryRouter>);
  expect(await screen.findByText(/requested: thing 3/)).toBeTruthy();
  expect(screen.getByText("23:45-05:45")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /^Approvals/ }));
  expect(screen.getByText(/requested: thing 3/)).toBeTruthy();
  expect(screen.queryByText(/completed: thing 2/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /^All/ }));
  fireEvent.click(screen.getByRole("button", { name: "Mark all read" }));
  await waitFor(() => expect(JSON.parse(window.localStorage.getItem("ui.notifications.read") ?? "{}").ids.sort()).toEqual([1, 2, 3]));
});

// --- Settings -----------------------------------------------------------------------------------

it("says Telegram is not connected and names the config keys", async () => {
  const summary: SettingsSummary = {
    general: [{ label: "Assistant name", value: "Helper", key: "AOS_AGENT_NAME", how: "Set it in .env and restart." }],
    integrations: {
      telegram: { connected: false, why: "No chat id is set.", keys: ["telegram.chat_id"], how: "Edit config.toml" },
      channels: [{ name: "console", reach: "local only", order: "primary" }],
      social: [{ workspace: "ghumr", workspace_name: "GHUMR", platform: "instagram", handle: "@g", connected: false, credential: "meta_token_ghumr" }],
    },
    notifications: [], security: [], ai: [], appearance: [],
    system: { rows: [], backups: [], backup_folder: "backups/dev" },
  };
  answer = (url) => (url === "/api/settings/summary" ? { status: 200, body: summary } : null);
  render(<MemoryRouter initialEntries={["/settings"]}><Settings /></MemoryRouter>);
  fireEvent.click(await screen.findByRole("button", { name: /^General/ }));
  expect(await screen.findByText("AOS_AGENT_NAME")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /All settings/ }));
  fireEvent.click(screen.getByRole("button", { name: /^Integrations/ }));
  expect((await screen.findAllByText("not connected")).length).toBe(2);
  expect(screen.getByText("No chat id is set.")).toBeTruthy();
  expect(screen.getByText("telegram.chat_id")).toBeTruthy();
  expect(screen.getByText("GHUMR")).toBeTruthy();
});

// --- the command bar, the Today card and the keyboard ---------------------------------------------

it("sends the command bar's text through /api/command and shows the assistant's question", async () => {
  answer = (url, method) =>
    method === "POST" && url === "/api/command"
      ? { status: 200, body: { ok: true, lines: ["Which workspace - GHUMR or GHUMR Bazaar?"], job: "" } }
      : url.startsWith("/api/talk") ? { status: 200, body: { talk: [] } } : null;
  render(<MemoryRouter><CommandBar /></MemoryRouter>);
  fireEvent.change(screen.getByLabelText("Command"), { target: { value: "update on sales" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByText("Which workspace - GHUMR or GHUMR Bazaar?")).toBeTruthy();
  expect(screen.getByText("update on sales")).toBeTruthy();
  const sent = calls.find((c) => c.url === "/api/command");
  expect(sent?.body).toEqual({ text: "update on sales", member: "team" }); // the team chat is the default pick
  expect(calls.some((c) => c.method === "POST" && c.url === "/api/talk")).toBe(false);
});

it("renders the advisor's plan on the Today card", async () => {
  answer = (url) =>
    url === "/api/today"
      ? {
          status: 200,
          body: {
            date: "2026-11-28",
            now: { title: "Fix the signup", project: "railzy", reason: "Highest score in 60 minutes", band: "P1", score: 4.2, window_minutes: 60 },
            plan: [{ start: "10:00", title: "Fix the signup", band: "P1", minutes: 45 }],
            not_today: [{ title: "Tidy the backlog", why: "no room" }],
            capacity: { available: 300, planned: 45, held_back: 60 },
            worth_dropping: [{ title: "Old idea", why: "untouched for 40 days", suggestion: "drop" }],
            ranking: [],
          },
        }
      : null;
  render(<MemoryRouter><TodayPlan /></MemoryRouter>);
  expect(await screen.findByText("Highest score in 60 minutes")).toBeTruthy();
  expect(screen.getByText("10:00")).toBeTruthy();
  expect(screen.getByText(/Not today: Tidy the backlog/)).toBeTruthy();
  const dropping = screen.getByRole("region", { name: "Worth dropping" });
  expect(within(dropping).getByText("Old idea")).toBeTruthy();
});

it("runs a card control from the keyboard without opening the drawer", async () => {
  answer = (url) =>
    url.startsWith("/api/tasks/job/")
      ? { status: 200, body: { ...job("a", "in_progress"), log: [], dependencies: [], attempts: [], approvals: [], tokens: 0, files: [] } }
      : null;
  render(at("/tasks"));
  const card = await screen.findByRole("button", { name: "Open Task a" });
  const pause = within(card).getByRole("button", { name: "Pause" });
  fireEvent.keyDown(pause, { key: "Enter" });
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.click(pause); // a real Enter on a button also clicks it; the card must not have swallowed it
  await waitFor(() => expect(calls.some((c) => c.url === "/api/jobs/a/pause")).toBe(true));
  fireEvent.keyDown(card, { key: "Enter" });
  expect(await screen.findByRole("dialog", { name: "Task detail" })).toBeTruthy();
  expect(screen.getByRole("dialog").getAttribute("aria-modal")).toBe("true");
});

it("shows who handed a job over, on the card and in the drawer", async () => {
  current = board([job("h", "in_progress", { member: "manager", member_name: "Meera Kapoor", initials: "MK", requested_by: "growth", requested_by_name: "Kabir", parent: "k1" })]);
  answer = (url) =>
    url.startsWith("/api/tasks/job/")
      ? { status: 200, body: { ...current.jobs[0], log: [], dependencies: [], attempts: [], approvals: [], tokens: 0, files: [] } }
      : null;
  render(at("/tasks"));
  const card = await screen.findByRole("button", { name: "Open Task h" });
  expect(within(card).getByText(/Meera Kapoor · from Kabir/)).toBeTruthy();
  fireEvent.click(card);
  const drawer = await screen.findByRole("dialog", { name: "Task detail" });
  expect(within(drawer).getByRole("link", { name: "Kabir" }).getAttribute("href")).toBe("/team/growth");
});

import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { AlarmView, AlarmsDoc } from "../lib/alarms";
import type { ReportDoc } from "../lib/reports";
import type { StudioDoc } from "../lib/studio";
import { Alarms } from "./Alarms";
import { Reports } from "./Reports";
import { Studio } from "./Studio";
import { Dev } from "./Dev";
import { AlarmForm } from "./alarms/AlarmForm";
import { Wizard } from "./studio/Wizard";

let live: { project: string; lastEvent: null; refresh: () => void; overview: { projects: { key: string; name: string }[] } };
vi.mock("../lib/live", () => ({ useLive: () => live, ALL: "all" }));

let calls: { method: string; url: string; body: unknown }[];
let reply: (url: string, method: string) => { status: number; body: unknown } | null;

const doc = (over: Partial<ReportDoc> = {}): ReportDoc => ({
  range: 30, ranges: [7, 30, 90], project: "all", since: "2026-10-29T00:00:00Z",
  kpis: {
    tasks_completed: 12, tasks_failed: 1, qa_runs: 4, qa_completion_rate: 75, videos_made: 3,
    model_calls: 1500, model_tokens: 250000, model_cost_usd: 1.5,
  },
  trend: Array.from({ length: 30 }, (_, i) => ({ day: `2026-11-${String((i % 28) + 1).padStart(2, "0")}`, completed: i % 5, failed: 0 })),
  by_workspace: [{ key: "ghumr", name: "GHUMR", completed: 8 }, { key: "bazaar", name: "GHUMR Bazaar", completed: 4 }],
  performers: [{ key: "qa", name: "Quinn", initials: "QU", colour: "#5af0aa", completed: 6, failed: 1, success_rate: 85.7 }],
  empty: false, zone: "Asia/Kolkata",
  ...over,
});

beforeEach(() => {
  live = { project: "all", lastEvent: null, refresh: vi.fn(), overview: { projects: [{ key: "ghumr", name: "GHUMR" }] } };
  calls = [];
  reply = () => null;
  vi.stubGlobal("confirm", vi.fn(() => true));
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    const custom = reply(url, method);
    const answer = custom ?? { status: 200, body: {} };
    return { ok: answer.status < 400, status: answer.status, json: async () => answer.body };
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

// --- Reports & Analytics: range and workspace filters ---

it("reads the report for the chosen range and the shell's workspace, and charts it", async () => {
  live.project = "ghumr";
  reply = (url) => (url.startsWith("/api/reports?") ? { status: 200, body: doc({ project: "ghumr" }) } : null);
  render(<MemoryRouter><Reports /></MemoryRouter>);

  expect(await screen.findByText("Tasks Completed")).toBeTruthy();
  expect(calls[0].url).toBe("/api/reports?days=30&project=ghumr");
  expect(screen.getByText("75%")).toBeTruthy();
  expect(screen.getByText("QA Pass Rate")).toBeTruthy();
  expect(screen.getByText("of 4 QA jobs that finished")).toBeTruthy();
  expect(screen.getByText(/1\.5K calls/)).toBeTruthy();
  expect(screen.getByRole("img", { name: /Tasks completed per day over 30 days/ })).toBeTruthy();
  expect(screen.getByRole("img", { name: "12 tasks by workspace" })).toBeTruthy();
  expect(screen.getByText("Quinn")).toBeTruthy();

  fireEvent.change(screen.getByLabelText("Range"), { target: { value: "7" } });
  await waitFor(() => expect(calls.some((c) => c.url === "/api/reports?days=7&project=ghumr")).toBe(true));
});

it("says plainly when a range has no data, and shows no QA percentage", async () => {
  reply = () => ({
    status: 200,
    body: doc({
      empty: true, trend: [], by_workspace: [], performers: [],
      kpis: { tasks_completed: 0, tasks_failed: 0, qa_runs: 0, qa_completion_rate: null, videos_made: 0, model_calls: 0, model_tokens: 0, model_cost_usd: 0 },
    }),
  });
  render(<MemoryRouter><Reports /></MemoryRouter>);
  expect(await screen.findByText(/Nothing happened in this range/)).toBeTruthy();
  expect(screen.getByText("no QA job finished in this range")).toBeTruthy();
  expect(screen.getByText("No task finished in this range yet.")).toBeTruthy();
  expect(screen.queryByText("0%")).toBeNull();
});

it("opens the money tab and adds an earning through the form", async () => {
  reply = (url, method) => {
    if (url === "/api/reports/money" && method === "GET") {
      return {
        status: 200,
        body: {
          position: { gross: "Rs 0", spent: "Rs 0", net: "Rs 0", loss_making: false, burn: "Rs 0", pipeline: "Rs 0", slipped: 0 },
          projects: [], warnings: [], earnings: [], expenses: [],
          options: { streams: ["freelance"], certainties: ["actual"], categories: ["tools"], recurrences: ["one-off"], projects: [] },
        },
      };
    }
    if (url === "/api/reports/money/earning") return { status: 200, body: { ok: true, message: "Recorded Rs 40,000 from freelance." } };
    return null;
  };
  render(<MemoryRouter initialEntries={["/reports?tab=money"]}><Reports /></MemoryRouter>);
  fireEvent.change(await screen.findByLabelText("Earning amount in rupees"), { target: { value: "40000" } });
  fireEvent.click(screen.getByText("Add earning"));
  expect(await screen.findByText("Recorded Rs 40,000 from freelance.")).toBeTruthy();
  const posted = calls.find((c) => c.url === "/api/reports/money/earning");
  expect(posted?.body).toMatchObject({ amount: "40000", stream: "freelance", certainty: "actual" });
});

// --- Alarms: the form ---

const FUTURE = "2999-01-01";

it("posts a one-time alarm with its date and time", async () => {
  reply = () => ({ status: 200, body: { ok: true, message: "Alarm added." } });
  const done = vi.fn();
  render(<AlarmForm zone="Asia/Kolkata" done={done} cancel={() => {}} />);
  fireEvent.change(screen.getByPlaceholderText("Review the GHUMR campaign"), { target: { value: "Review GHUMR campaign" } });
  fireEvent.change(screen.getByLabelText(/^Date/), { target: { value: FUTURE } });
  fireEvent.change(screen.getByLabelText(/^Time/), { target: { value: "11:00" } });
  fireEvent.click(screen.getByText("Add alarm"));
  await waitFor(() => expect(done).toHaveBeenCalledWith("Alarm added."));
  expect(calls[0]).toMatchObject({
    method: "POST", url: "/api/alarms",
    body: { title: "Review GHUMR campaign", schedule: "once", date: FUTURE, time: "11:00", channel: "telegram", critical: false },
  });
});

it("blocks a past time inline without asking the server, keeping what was typed", async () => {
  render(<AlarmForm zone="Asia/Kolkata" done={() => {}} cancel={() => {}} />);
  const title = screen.getByPlaceholderText("Review the GHUMR campaign") as HTMLInputElement;
  fireEvent.change(title, { target: { value: "Late" } });
  fireEvent.change(screen.getByLabelText(/^Date/), { target: { value: "2020-01-01" } });
  fireEvent.click(screen.getByText("Add alarm"));
  expect((await screen.findByRole("alert")).textContent).toMatch(/already passed/);
  expect(calls).toHaveLength(0);
  expect(title.value).toBe("Late");
});

it("shows the server's refusal under the form", async () => {
  reply = () => ({ status: 400, body: { ok: false, message: "Choose where it should reach you." } });
  render(<AlarmForm zone="Asia/Kolkata" done={() => {}} cancel={() => {}} />);
  fireEvent.change(screen.getByPlaceholderText("Review the GHUMR campaign"), { target: { value: "Gym" } });
  fireEvent.change(screen.getByLabelText(/^Repeats/), { target: { value: "daily" } });
  fireEvent.click(screen.getByText("Add alarm"));
  expect((await screen.findByRole("alert")).textContent).toBe("Choose where it should reach you.");
});

it("offers the monthly day and the weekly days only for those schedules", () => {
  render(<AlarmForm zone="UTC" done={() => {}} cancel={() => {}} />);
  expect(screen.queryByLabelText(/Day of the month/)).toBeNull();
  fireEvent.change(screen.getByLabelText(/^Repeats/), { target: { value: "monthly" } });
  expect(screen.getByLabelText(/Day of the month/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText(/^Repeats/), { target: { value: "weekly" } });
  expect(screen.getByText("Wed")).toBeTruthy();
  expect(screen.queryByLabelText(/Day of the month/)).toBeNull();
});

const alarm = (over: Partial<AlarmView> = {}): AlarmView => ({
  key: "alarm-1", title: "Review GHUMR campaign", body: "Review GHUMR campaign", kind: "alarm", channel: "telegram",
  critical: false, enabled: true, seeded: false,
  schedule: { type: "once", time: "11:00", date: "2999-01-01", days: [0, 1, 2, 3, 4, 5, 6], month_day: null },
  describe: "once on 1 Jan 2999 at 11:00", next_due_at: "2999-01-01T05:30:00Z", next_local: "Wed 1 Jan, 11:00",
  last_fired_at: "", last_local: "", snooze_until: "", acknowledged_at: "", ringing: false, state: "scheduled", ...over,
});
const alarms = (rows: AlarmView[]): AlarmsDoc => ({
  zone: "Asia/Kolkata", now: "2026-11-28T00:00:00Z", snooze_minutes: [10, 30], alarms: rows,
  ringing: rows.filter((r) => r.ringing).map((r) => r.key),
});

it("lists alarms with schedule, channel, next and last run, and edits one", async () => {
  reply = (url, method) => (url === "/api/alarms" && method === "GET" ? { status: 200, body: alarms([alarm({ last_local: "Mon 1 Dec, 11:00" })]) } : null);
  render(<MemoryRouter><Alarms /></MemoryRouter>);
  expect(await screen.findByText("once on 1 Jan 2999 at 11:00")).toBeTruthy();
  expect(screen.getByText("Telegram")).toBeTruthy();
  expect(screen.getByText("Wed 1 Jan, 11:00")).toBeTruthy();
  expect(screen.getByText("Mon 1 Dec, 11:00")).toBeTruthy();
  expect(screen.getByText(/all times in Asia\/Kolkata/)).toBeTruthy();
  expect(screen.queryByText("Snooze 10 min")).toBeNull(); // only a ringing alarm can be snoozed
  fireEvent.click(screen.getByLabelText(/More actions for Review GHUMR campaign/));
  fireEvent.click(screen.getByText("Edit"));
  expect((screen.getByDisplayValue("Review GHUMR campaign") as HTMLInputElement).value).toBe("Review GHUMR campaign");
});

it("turns an alarm off with its switch and snoozes one that has gone off", async () => {
  reply = (url, method) => {
    if (url === "/api/alarms" && method === "GET") {
      return { status: 200, body: alarms([alarm({ last_fired_at: "2026-11-28T05:30:00Z", ringing: true, state: "ringing" })]) };
    }
    return { status: 200, body: { ok: true, message: "Done." } };
  };
  render(<MemoryRouter><Alarms /></MemoryRouter>);
  const ringing = await screen.findByLabelText("Alarms ringing now");
  fireEvent.click(within(ringing).getByText("Snooze 10 min"));
  await waitFor(() => expect(calls.some((c) => c.url === "/api/alarms/alarm-1/snooze" && (c.body as { minutes: number }).minutes === 10)).toBe(true));
  fireEvent.click(screen.getByRole("switch", { name: /enabled/ }));
  await waitFor(() => expect(calls.some((c) => c.url === "/api/alarms/alarm-1/enabled" && (c.body as { enabled: boolean }).enabled === false)).toBe(true));
});

// --- The video wizard ---

const studio: StudioDoc = {
  project: "all",
  workspaces: [{ key: "ghumr", name: "GHUMR", brand: "ghumr" }],
  videos: [], images: [], brands: [], makers: { animates: false },
};

const wizardReply = (url: string, method: string) => {
  if (url.startsWith("/api/studio/products")) {
    return { status: 200, body: { brand: "ghumr", total: 2, products: [{ url: "https://ghumr.in/product/cotton-kurta", title: "Cotton Kurta" }, { url: "https://ghumr.in/product/silk-saree", title: "Silk Saree" }] } };
  }
  if (url.startsWith("/api/studio/product?")) {
    return { status: 200, body: { url: "https://ghumr.in/product/cotton-kurta", title: "Cotton Kurta", price: "Rs 999", category: "Kurta", description: "Soft", images: [] } };
  }
  if (url === "/api/studio/videos" && method === "POST") return { status: 200, body: { ok: true, job: "j1", message: "Video brief sent to the manager: Cotton Kurta" } };
  return null;
};

it("walks the wizard from product to the manager's brief", async () => {
  reply = wizardReply;
  const sent = vi.fn();
  render(<MemoryRouter><Wizard studio={studio} initialProject="ghumr" sent={sent} /></MemoryRouter>);

  fireEvent.click(await screen.findByText("Cotton Kurta", { selector: "button" }));
  fireEvent.click(screen.getByText("Next"));
  fireEvent.change(screen.getByLabelText("Scene 1 caption"), { target: { value: "Soft cotton" } });
  fireEvent.click(screen.getByText("Add scene"));
  fireEvent.change(screen.getByLabelText("Scene 2 caption"), { target: { value: "Made to move" } });
  fireEvent.change(screen.getByLabelText("Scene 2 seconds"), { target: { value: "5" } });
  fireEvent.click(screen.getByText("Next"));
  fireEvent.change(screen.getByPlaceholderText(/Spoken script/), { target: { value: "Wear your journey." } });
  fireEvent.click(screen.getByText("Next"));
  expect(screen.getByText("Soft cotton (3s)")).toBeTruthy();
  fireEvent.click(screen.getByText("Send to the manager"));

  await waitFor(() => expect(sent).toHaveBeenCalledWith("Video brief sent to the manager: Cotton Kurta"));
  const posted = calls.find((c) => c.url === "/api/studio/videos");
  expect(posted?.body).toEqual({
    project: "ghumr", product_url: "https://ghumr.in/product/cotton-kurta", title: "Cotton Kurta", concept: "",
    scenes: [{ caption: "Soft cotton", seconds: 3, prompt: "" }, { caption: "Made to move", seconds: 5, prompt: "" }],
    voiceover: "Wear your journey.", end_card: "",
  });
});

it("holds the wizard on each step until it is complete", async () => {
  reply = wizardReply;
  render(<MemoryRouter><Wizard studio={studio} initialProject="" sent={() => {}} /></MemoryRouter>);
  fireEvent.click(screen.getByText("Next"));
  expect((await screen.findByRole("alert")).textContent).toMatch(/Choose the workspace/);
  fireEvent.change(screen.getByLabelText("Project"), { target: { value: "ghumr" } });
  fireEvent.click(screen.getByText("Next"));
  expect((await screen.findByRole("alert")).textContent).toMatch(/Pick the product/);
  fireEvent.click(await screen.findByText("Silk Saree", { selector: "button" }));
  fireEvent.click(screen.getByText("Next"));
  fireEvent.click(screen.getByText("Next"));
  expect((await screen.findByRole("alert")).textContent).toMatch(/Scene 1 needs a caption/);
  expect(calls.some((c) => c.url === "/api/studio/videos")).toBe(false);
});

it("shows the server's refusal and keeps the wizard where it was", async () => {
  reply = (url, method) =>
    url === "/api/studio/videos" && method === "POST"
      ? { status: 400, body: { ok: false, message: "manager cannot work there" } }
      : wizardReply(url, method);
  const sent = vi.fn();
  render(<MemoryRouter><Wizard studio={studio} initialProject="ghumr" sent={sent} /></MemoryRouter>);
  fireEvent.click(await screen.findByText("Cotton Kurta", { selector: "button" }));
  fireEvent.click(screen.getByText("Next"));
  fireEvent.change(screen.getByLabelText("Scene 1 caption"), { target: { value: "Soft" } });
  fireEvent.click(screen.getByText("Next"));
  fireEvent.click(screen.getByText("Next"));
  fireEvent.click(screen.getByText("Send to the manager"));
  expect((await screen.findByRole("alert")).textContent).toBe("manager cannot work there");
  expect(sent).not.toHaveBeenCalled();
  expect(screen.getByText("Send to the manager")).toBeTruthy();
});

// --- Development Center ---

it("asks QA to run the tests for a repository and shows an unreadable one as an error card", async () => {
  reply = (url, method) => {
    if (url.startsWith("/api/dev?")) {
      return {
        status: 200,
        body: {
          project: "all",
          repos: [
            { key: "ghumr", name: "GHUMR", project: "ghumr", open_jobs: [], last_runs: [], state: { branch: "main", changes_total: 2, changes: [{ state: "M", path: "a.ts" }], commits: [{ hash: "abc1234", author: "A", at: "2026-11-28T00:00:00Z", subject: "Fix checkout" }], scripts: ["test"] } },
            { key: "ghost", name: "Ghost", project: "", open_jobs: [], last_runs: [], state: { error: "D:/x is not a git repository" } },
          ],
        },
      };
    }
    if (url === "/api/dev/jobs" && method === "POST") return { status: 200, body: { ok: true, message: "Asked Quinn: Run tests: GHUMR" } };
    return null;
  };
  render(<MemoryRouter><Dev /></MemoryRouter>);
  expect(await screen.findByText("Fix checkout")).toBeTruthy();
  expect(screen.getByText("2 uncommitted changes")).toBeTruthy();
  const alert = screen.getByRole("alert");
  expect(alert.textContent).toBe("This repository cannot be read: D:/x is not a git repository");
  fireEvent.click(screen.getByText("Run Tests"));
  await waitFor(() => expect(calls.some((c) => c.url === "/api/dev/jobs" && JSON.stringify(c.body) === JSON.stringify({ repo: "ghumr", kind: "tests" }))).toBe(true));
  expect(await screen.findByText("Asked Quinn: Run tests: GHUMR")).toBeTruthy();
});

it("keeps an open edit form open when a row action finishes", async () => {
  reply = (url, method) => {
    if (url === "/api/alarms" && method === "GET") {
      return { status: 200, body: alarms([alarm({ last_fired_at: "2026-11-28T05:30:00Z", ringing: true, state: "ringing" }), alarm({ key: "alarm-2", title: "Other" })]) };
    }
    return { status: 200, body: { ok: true, message: "Snoozed." } };
  };
  render(<MemoryRouter><Alarms /></MemoryRouter>);
  await screen.findByText("Other");
  fireEvent.click(screen.getByLabelText(/More actions for Other/));
  fireEvent.click(screen.getByText("Edit"));
  expect(screen.getByText("Edit: Other")).toBeTruthy();
  fireEvent.click(screen.getAllByText("Snooze 10 min")[0]);
  await waitFor(() => expect(calls.some((c) => c.url === "/api/alarms/alarm-1/snooze")).toBe(true));
  await screen.findByText("Snoozed.");
  expect(screen.getByText("Edit: Other")).toBeTruthy();
});

it("will not reach the review step until every earlier step is complete", async () => {
  reply = wizardReply;
  render(<MemoryRouter><Wizard studio={studio} initialProject="ghumr" sent={() => {}} /></MemoryRouter>);
  fireEvent.click(await screen.findByText("Cotton Kurta", { selector: "button" }));
  fireEvent.click(screen.getByText("Review & Send", { selector: "button" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/Scene 1 needs a caption/);
  expect(screen.queryByText("Send to the manager")).toBeNull();
});

it("keeps the wizard's answers when the studio switches tabs", async () => {
  reply = (url) => (url.startsWith("/api/studio?") ? { status: 200, body: studio } : wizardReply(url, "GET"));
  render(<MemoryRouter initialEntries={["/content"]}><Studio /></MemoryRouter>);
  fireEvent.change(await screen.findByLabelText("Project"), { target: { value: "ghumr" } });
  fireEvent.click(screen.getByRole("tab", { name: "My Videos" }));
  fireEvent.click(screen.getByRole("tab", { name: "Create Video" }));
  expect((screen.getByLabelText("Project") as HTMLSelectElement).value).toBe("ghumr");
});

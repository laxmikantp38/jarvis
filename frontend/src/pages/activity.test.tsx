import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../app/App";
import fixture from "../fixtures/overview.json";
import type { ActivityDetail, ActivityPage, Lifecycle } from "../lib/activityTypes";

class Quiet {
  readyState = 1;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: (() => void) | null = null;
  addEventListener() {}
  close() {}
}

const ROW: Lifecycle = {
  job_id: "ceo00001", title: "ask Kiara to fix the jhumki page", status: "ok", project: "ghumr",
  created_at: "2026-12-05T09:00:00+00:00", finished_at: "2026-12-05T09:01:00+00:00", duration_ms: 60_000,
  command: { at: "2026-12-05T09:00:00+00:00", text: "ask Kiara to fix the jhumki page", channel: "telegram", workspace: "ghumr" },
  members: ["chief", "engineer", "qa"], models: ["nvidia/kimi", "groq/llama"], jobs: 3, model_calls: 3, failed_calls: 1, tool_runs: 2,
};
const NAMES = { chief: "Chief", engineer: "Kiara Malhotra", qa: "Ananya Iyer" };
const PAGE: ActivityPage = {
  lifecycles: [ROW], next: "", names: NAMES,
  options: { members: [{ key: "engineer", name: "Kiara Malhotra" }], modules: ["tool", "model"], statuses: ["ok", "failed"], providers: [{ id: "nvidia", name: "NVIDIA" }, { id: "groq", name: "Groq" }] },
};
const at = (m: number) => `2026-12-05T09:0${m}:00+00:00`;
const DETAIL: ActivityDetail = {
  lifecycle: ROW, command: ROW.command, names: NAMES, outcome: { status: "ok", result: "Done: the jhumki page is fixed." },
  tree: {
    job_id: "ceo00001", member: "chief", title: "ask Kiara to fix the jhumki page", status: "ok", state: "completed", level: 0, project: "ghumr",
    created_at: at(0), started_at: at(0), finished_at: at(9), duration_ms: 540_000, result: "",
    items: [
      { kind: "model", at: at(1), provider: "nvidia", model: "kimi", status: "ok", outcome: "ok", latency_ms: 900, tokens: 120, cost_usd: 0, fallback_from: "", error: "" },
      {
        kind: "job", at: at(2), job: {
          job_id: "dev00001", member: "engineer", title: "Fix the jhumki page", status: "ok", state: "completed", level: 1, project: "ghumr",
          created_at: at(2), started_at: at(2), finished_at: at(8), duration_ms: 360_000, result: "",
          items: [
            { kind: "model", at: at(3), provider: "groq", model: "llama", status: "ok", outcome: "ok", latency_ms: 700, tokens: 90, cost_usd: 0, fallback_from: "nvidia/kimi", error: "" },
            { kind: "tool", at: at(4), tool: "repo.status", result: "ok", duration_ms: 2000, summary: "status: 2 files changed", partial: false },
            { kind: "approval", at: at(5), state: "approved", tool: "shell.run", target: "npm test", approval_id: "a1" },
            {
              kind: "job", at: at(6), job: {
                job_id: "qa000001", member: "qa", title: "Check the jhumki fix", status: "ok", state: "completed", level: 2, project: "ghumr",
                created_at: at(6), started_at: at(6), finished_at: at(7), duration_ms: 60_000, result: "PASS",
                items: [{ kind: "qa", at: at(7), verdict: "pass", summary: "PASS: 12 passed" }],
              },
            },
          ],
        },
      },
    ],
  },
};

let urls: string[];

beforeEach(() => {
  urls = [];
  vi.stubGlobal("EventSource", Quiet);
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    urls.push(url);
    let body: unknown = { talk: [] };
    if (url.includes("/api/overview")) body = { ...fixture, project: "all" };
    else if (url.includes("/api/events")) body = { types: ["task.created"] };
    else if (url.startsWith("/api/projects")) body = { projects: [{ key: "ghumr", name: "GHUMR" }] };
    else if (url.startsWith("/api/activity/job/")) body = DETAIL;
    else if (url.startsWith("/api/activity")) body = url.includes("status=failed") && url.includes("provider=groq") ? { ...PAGE, lifecycles: [] } : PAGE;
    return { ok: true, status: 200, json: async () => body };
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const open = () => render(<MemoryRouter initialEntries={["/activity"]}><App /></MemoryRouter>);
const main = () => within(screen.getByRole("main"));

it("is in the navigation and lists one row per lifecycle", async () => {
  open();
  expect(screen.queryByRole("navigation", { name: "Sections" })).toBeNull(); // no sidebar: it opens from the top bar
  fireEvent.click(await screen.findByRole("button", { name: "Open menu" }));
  const nav = await screen.findByRole("navigation", { name: "Sections" });
  expect(within(nav).getByRole("link", { name: /Activity Log/ })).toBeTruthy();
  const row = await main().findByRole("button", { name: "ask Kiara to fix the jhumki page" });
  expect(row).toBeTruthy();
  expect(main().getByText("Chief, Kiara Malhotra, Ananya Iyer")).toBeTruthy();
  expect(main().getByText("(1 failed)")).toBeTruthy();
});

it("sends the filters to the API and shows when nothing matches", async () => {
  open();
  await main().findByRole("button", { name: "ask Kiara to fix the jhumki page" });
  fireEvent.change(main().getByLabelText("Filter by provider"), { target: { value: "groq" } });
  fireEvent.change(main().getByLabelText("Filter by status"), { target: { value: "failed" } });
  await main().findByText("Nothing matches these filters.");
  expect(urls.some((u) => u.includes("provider=groq") && u.includes("status=failed"))).toBe(true);
  fireEvent.change(main().getByLabelText("Search commands and tasks"), { target: { value: "jhumki" } });
  fireEvent.submit(main().getByRole("search"));
  await waitFor(() => expect(urls.some((u) => u.includes("q=jhumki"))).toBe(true));
});

it("opens the drawer with the tree: command, Chief of Staff job, Kiara job with model and tools, QA, outcome", async () => {
  open();
  fireEvent.click(await main().findByRole("button", { name: "ask Kiara to fix the jhumki page" }));
  const drawer = await screen.findByRole("dialog", { name: "Lifecycle" });
  await within(drawer).findByText(/Done: the jhumki page is fixed/);
  expect(within(drawer).getByText('"ask Kiara to fix the jhumki page"')).toBeTruthy();
  const dev = within(drawer).getByTestId("job-dev00001");
  const qa = within(dev).getByTestId("job-qa000001");
  expect(within(dev).getByText("repo.status")).toBeTruthy();
  expect(within(dev).getByText("fallback from nvidia/kimi")).toBeTruthy();
  expect(within(qa).getByText("QA result")).toBeTruthy();
  expect(within(qa).getByText("pass")).toBeTruthy();
  expect(within(drawer).getByText("Ananya Iyer")).toBeTruthy();
  const text = drawer.textContent ?? "";
  const order = ["Command", "Chief", "Kiara Malhotra", "repo.status", "Ananya Iyer", "QA result", "Outcome"].map((w) => text.indexOf(w));
  expect(order.every((n) => n >= 0)).toBe(true);
  expect([...order].sort((a, b) => a - b)).toEqual(order);
  fireEvent.click(within(drawer).getByRole("button", { name: "Close lifecycle" }));
  expect(screen.queryByRole("dialog", { name: "Lifecycle" })).toBeNull();
});

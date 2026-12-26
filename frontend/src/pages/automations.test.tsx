import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { AutomationHistory, AutomationView, AutomationsDoc } from "../lib/automations";
import { Automations } from "./Automations";

vi.mock("../lib/live", () => ({ useLive: () => ({ lastEvent: null, overview: null }), ALL: "all" }));
vi.mock("../components/OfficeBackdrop", () => ({ OfficeBackdrop: () => null }));

const weekPlan: AutomationView = {
  id: "auto-1", name: "Week plan", member: "manager", member_name: "Meera Kapoor", workspace: "ghumr",
  instructions: "Plan the week's GHUMR posts.", trigger: "schedule",
  schedule: { type: "weekly", time: "10:00", date: "", days: [0], month_day: null },
  describe: "Mon at 10:00", enabled: true, notify: "finish", catch_up: false, catch_up_pending: false,
  seeded: false, tools: ["marketing."], status: "scheduled", next_due_at: "2026-12-07T04:30:00Z",
  next_local: "Mon 7 Dec, 10:00",
  last_run: {
    id: 3, fired_at: "2026-11-30T04:30:00Z", fired_local: "Mon 30 Nov, 10:00", due_local: "Mon 30 Nov, 10:00",
    trigger: "schedule", job_id: "j9", outcome: "failed", outcome_label: "failed", ok: false,
    error: "I could not finish this: no plan", finished_local: "Mon 30 Nov, 10:20",
  },
};
const daily: AutomationView = {
  ...weekPlan, id: "daily-summary", name: "Daily summary", member: "chief", member_name: "Chief", workspace: "",
  describe: "every day at 21:00", enabled: false, seeded: true, status: "paused", next_local: "", last_run: null,
};

let doc: AutomationsDoc;
let history: AutomationHistory;
let calls: { method: string; url: string; body: unknown }[];

beforeEach(() => {
  doc = {
    available: true, zone: "Asia/Kolkata", automations: [weekPlan, daily],
    members: [
      { key: "chief", name: "Chief", title: "Chief of Staff", workspaces: ["*"] },
      { key: "manager", name: "Meera Kapoor", title: "Social Media & Content Manager", workspaces: ["ghumr", "bazaar"] },
    ],
    workspaces: [{ key: "ghumr", name: "GHUMR" }, { key: "etu", name: "Explore The Unmapped" }],
    notify: ["finish", "failure", "never"],
  };
  history = { id: "auto-1", runs: [weekPlan.last_run!] };
  calls = [];
  vi.stubGlobal("confirm", vi.fn(() => true));
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    const body = method !== "GET" ? { ok: true, message: "Done." } : url.endsWith("/history") ? history : doc;
    return { ok: true, status: 200, json: async () => body };
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const posted = (url: string) => calls.find((c) => c.method !== "GET" && c.url === url);

it("lists each automation with its status, next run and last outcome", async () => {
  render(<Automations />);
  expect(await screen.findByText("Week plan")).toBeTruthy();
  expect(screen.getByText(/Mon at 10:00 · Meera Kapoor in ghumr/)).toBeTruthy();
  expect(screen.getByText("Mon 7 Dec, 10:00", { selector: "span" })).toBeTruthy();
  expect(screen.getByText("failed, Mon 30 Nov, 10:00")).toBeTruthy();
  expect(screen.getByText("built-in report")).toBeTruthy();
  expect(screen.getByText("1 Active Automation")).toBeTruthy();
  expect(screen.getAllByText("Delete")).toHaveLength(1); // a built-in report can only be paused
});

it("creates an automation from the form", async () => {
  render(<Automations />);
  fireEvent.click(await screen.findByText("+ New Automation"));
  fireEvent.change(screen.getByPlaceholderText("Plan the week's GHUMR posts"), { target: { value: "Week plan 2" } });
  fireEvent.change(screen.getByLabelText("Employee"), { target: { value: "manager" } });
  const spaces = within(screen.getByLabelText("Workspace")).getAllByRole("option").map((o) => o.textContent);
  expect(spaces).toEqual(["No workspace", "GHUMR"]); // only the workspaces she works in
  fireEvent.change(screen.getByLabelText("Workspace"), { target: { value: "ghumr" } });
  fireEvent.change(screen.getByLabelText("Instructions"), { target: { value: "Plan the posts." } });
  fireEvent.click(screen.getByText("Add automation"));
  await waitFor(() => expect(posted("/api/automations")).toBeTruthy());
  expect(posted("/api/automations")!.body).toEqual({
    name: "Week plan 2", member: "manager", workspace: "ghumr", instructions: "Plan the posts.",
    schedule: "weekly", time: "10:00", days: [0], notify: "finish", catch_up: false, enabled: true,
  });
});

it("pauses, runs now and deletes", async () => {
  render(<Automations />);
  fireEvent.click(await screen.findByRole("switch", { name: "Week plan enabled" }));
  await waitFor(() => expect(posted("/api/automations/auto-1/enabled")?.body).toEqual({ enabled: false }));
  fireEvent.click(screen.getAllByText("Run now")[0]);
  await waitFor(() => expect(posted("/api/automations/auto-1/run")).toBeTruthy());
  fireEvent.click(screen.getByText("Delete"));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url === "/api/automations/auto-1")).toBe(true));
});

it("shows the history with each error in a drawer", async () => {
  render(<Automations />);
  fireEvent.click((await screen.findAllByText("History"))[0]);
  const drawer = await screen.findByRole("dialog", { name: "History: Week plan" });
  expect(await within(drawer).findByText("I could not finish this: no plan")).toBeTruthy();
  expect(within(drawer).getByText(/Job j9, ended Mon 30 Nov, 10:20/)).toBeTruthy();
  fireEvent.click(within(drawer).getByText("Close"));
  expect(screen.queryByRole("dialog")).toBeNull();
});

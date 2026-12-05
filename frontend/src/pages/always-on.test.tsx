import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { StatusPill } from "../components/StatusPill";
import { asReport, failing, uptimeText } from "../lib/health";
import type { HealthReport } from "../lib/health";
import type { Overview } from "../lib/types";
import { HealthTile } from "./command/parts";
import { SystemControl } from "./settings/SystemControl";

vi.mock("../lib/live", () => ({ useLive: () => ({ overview: null }), ALL: "all" }));

const report = (extra: Partial<HealthReport> = {}): HealthReport => ({
  status: "ok",
  version: "1.2.3",
  uptime_seconds: 7500,
  paused: false,
  paused_since: "",
  pause_alarms: false,
  checks: [
    { key: "database", label: "Database", status: "ok", reason: "reachable" },
    { key: "scheduler", label: "Scheduler", status: "warn", reason: "last tick 120 s ago" },
    { key: "disk", label: "Disk space", status: "fail", reason: "1.0 GB free; below 2 GB" },
  ],
  passed: 1,
  total: 3,
  percent: 33,
  ...extra,
});

let current: HealthReport;
let calls: { method: string; url: string; body: unknown }[];

beforeEach(() => {
  current = report({ checks: report().checks.slice(0, 1), passed: 1, total: 1, percent: 100 });
  calls = [];
  vi.stubGlobal("confirm", vi.fn(() => true));
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      if (method === "POST" && url === "/api/system/pause") {
        current = { ...current, paused: true, paused_since: "2026-11-29T09:00:00Z" };
        return { ok: true, status: 200, json: async () => ({ ok: true, message: "Paused. 2 running jobs will park." }) };
      }
      if (method === "POST" && url === "/api/system/resume") {
        current = { ...current, paused: false };
        return { ok: true, status: 200, json: async () => ({ ok: true, message: "Resumed. 2 jobs back in the queue." }) };
      }
      if (method === "POST") return { ok: true, status: 200, json: async () => ({ ok: true, message: "Emergency stop done." }) };
      return { ok: true, status: 200, json: async () => current };
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("the pill says Paused in amber while paused, and System Online in green otherwise", () => {
  const view = render(<StatusPill healthy paused={false} passed={6} total={6} />);
  const online = screen.getByText("System Online").closest("span") as HTMLElement;
  expect(online.className).toContain("text-ok");
  view.rerender(<StatusPill healthy paused passed={6} total={6} />);
  const paused = screen.getByText("Paused").closest("span") as HTMLElement;
  expect(paused.className).toContain("text-warn");
  expect(paused.className).not.toContain("text-ok");
  expect(screen.queryByText("System Online")).toBeNull();
  view.rerender(<StatusPill healthy={false} paused={false} passed={4} total={6} />);
  expect(screen.getByText("Running with limits")).toBeTruthy();
});

it("a body that is not a health report is ignored, and the failing checks come worst first", () => {
  expect(asReport({ general: [] })).toBeNull();
  expect(asReport(null)).toBeNull();
  expect(failing(report()).map((c) => c.key)).toEqual(["disk", "scheduler"]);
  expect(uptimeText(7500)).toBe("2 h 5 min");
});

const machine: Overview["machine"] = { cpu: 10, memory: 40, disk: 50, uptime_hours: 3 };

it("the health tile shows the share of ok checks and lists the failing ones", () => {
  render(<MemoryRouter><HealthTile percent={90} machine={machine} report={report()} /></MemoryRouter>);
  expect(screen.getByText("33%")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /System Health/ }));
  expect(screen.getByText("1 of 3 checks passing")).toBeTruthy();
  expect(screen.getByText("Disk space")).toBeTruthy();
  expect(screen.getByText("1.0 GB free; below 2 GB")).toBeTruthy();
  expect(screen.getByText("Scheduler")).toBeTruthy();
  expect(screen.queryByText("Database")).toBeNull(); // only what is wrong is listed
  expect(screen.getByText("CPU")).toBeTruthy(); // the machine rows are still there
});

it("without a report the tile keeps showing the old figure", () => {
  render(<MemoryRouter><HealthTile percent={80} machine={machine} /></MemoryRouter>);
  expect(screen.getByText("80%")).toBeTruthy();
});

it("Settings > System pauses after a confirmation, then offers Resume", async () => {
  render(<SystemControl />);
  fireEvent.click(await screen.findByRole("button", { name: "Pause everything" }));
  expect(window.confirm).toHaveBeenCalledTimes(1);
  await waitFor(() => expect(calls.some((c) => c.url === "/api/system/pause")).toBe(true));
  expect(calls.find((c) => c.url === "/api/system/pause")?.body).toEqual({ pause_alarms: false });
  expect(await screen.findByText(/Paused\. 2 running jobs will park/)).toBeTruthy();
  fireEvent.click(await screen.findByRole("button", { name: "Resume" }));
  await waitFor(() => expect(calls.some((c) => c.url === "/api/system/resume")).toBe(true));
  expect(await screen.findByRole("button", { name: "Pause everything" })).toBeTruthy();
});

it("a declined confirmation sends nothing", async () => {
  vi.stubGlobal("confirm", vi.fn(() => false));
  render(<SystemControl />);
  fireEvent.click(await screen.findByRole("button", { name: "Pause everything" }));
  fireEvent.click(screen.getByRole("button", { name: "Emergency stop" }));
  expect(calls.filter((c) => c.method === "POST")).toEqual([]);
});

it("pause alarms too is sent when ticked", async () => {
  render(<SystemControl />);
  fireEvent.click(await screen.findByLabelText("Pause alarms too"));
  fireEvent.click(screen.getByRole("button", { name: "Pause everything" }));
  await waitFor(() => expect(calls.some((c) => c.url === "/api/system/pause")).toBe(true));
  expect(calls.find((c) => c.url === "/api/system/pause")?.body).toEqual({ pause_alarms: true });
});

it("the emergency stop is confirmed in the request as well as on screen", async () => {
  render(<SystemControl />);
  await screen.findByRole("button", { name: "Pause everything" });
  fireEvent.click(screen.getByRole("button", { name: "Emergency stop" }));
  expect(window.confirm).toHaveBeenCalledWith(expect.stringContaining("cancel every open job"));
  await waitFor(() => expect(calls.some((c) => c.url === "/api/system/stop")).toBe(true));
  expect(calls.find((c) => c.url === "/api/system/stop")?.body).toEqual({ confirm: true });
  expect(await screen.findByText("Emergency stop done.")).toBeTruthy();
});

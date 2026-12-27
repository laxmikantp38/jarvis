import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../app/App";
import fixture from "../fixtures/overview.json";
import type { CalendarItem, Creator, SocialWorkspace, WorkspaceDoc } from "../lib/workspaceTypes";

class Quiet {
  readyState = 1;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: (() => void) | null = null;
  addEventListener() {}
  close() {}
}

const SPACES = [
  { key: "ghumr", name: "GHUMR" },
  { key: "bazaar", name: "GHUMR Bazaar" },
  { key: "railzy", name: "Railzy" },
  { key: "etu", name: "Explore The Unmapped" },
];

const business = (key: string, name: string): SocialWorkspace => ({
  key, name, site: "", division: "business", accounts: [], campaigns: [], planned: [], posts: [], videos: [], captions: [],
  counts: { planned: 0, created: 0, waiting_approval: 0, published: 0 },
});

const item = (id: string, workspace: string, title: string, kind: CalendarItem["kind"] = "post"): CalendarItem => ({
  id, kind, title, detail: "", day: "2026-11-30", at: null, workspace, workspace_name: workspace, status: "",
});
const CALENDAR_ITEMS = [
  item("post:1", "ghumr", "Anarkali launch post"),
  item("deadline:1", "railzy", "Railzy signup fix", "deadline"),
  item("reel:1", "etu", "Jaipur food reel", "reel"),
  { ...item("trigger:1", "", "Morning brief", "trigger"), day: "2026-12-02" },
  { ...item("trigger:2", "", "Daily gym", "trigger"), day: "2026-12-03", detail: "every day at 06:30" },
];

const workspaceDoc = (key: string, down = false): WorkspaceDoc => ({
  project: { key, name: key === "railzy" ? "Railzy" : key, objective: "Grow", status: "active", site: "https://railzy.in", repo: "railzy", brand: "", summary: "", division: "business", workspace: true },
  social_accounts: [],
  jobs: { open: [], recent: [] },
  events: [],
  assets: [],
  memory: [],
  memory_total: 0,
  memory_offset: 0,
  health: down
    ? { url: "https://railzy.in", ok: false, status: 503, ms: 840, error: "HTTP 503", checked_at: "" }
    : { url: "https://railzy.in", ok: true, status: 200, ms: 20, error: "", checked_at: "" },
  counts: { open: 0, in_progress: 0, completed: 0 },
});

const creator = (): Creator => ({
  workspace: { key: "etu", name: "Explore The Unmapped", site: "" },
  accounts: [{ platform: "youtube", handle: "@ExploreTheUnmapped", url: "https://youtube.com/@ExploreTheUnmapped", connected: false, credential: "" }],
  calendar: { days: [], gaps: [], ready: 0, thin: true },
  footage: { clips: 2, days_to_fill: 7, shortfall: 5, short: true, summary: "Short by 5 days." },
  pipeline: [], ideas: [], tasks: [], seo: [], thumbnails: [], shorts: [],
  performance: { note: "Entered by hand.", readings: [], findings: [], totals: null },
  channels: [],
});

let calls: { method: string; url: string; body: unknown }[];

beforeEach(() => {
  calls = [];
  window.localStorage.clear();
  vi.stubGlobal("EventSource", Quiet);
  vi.stubGlobal("confirm", vi.fn(() => true));
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ method: init?.method ?? "GET", url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    let body: unknown = { talk: [] };
    const asked = new URL(url, "http://x").searchParams;
    if (url.includes("/api/overview")) body = { ...fixture, project: asked.get("project") ?? "all" };
    else if (url.includes("/api/events")) body = { types: ["task.created"] };
    else if (url.startsWith("/api/projects")) body = { projects: SPACES };
    else if (url.startsWith("/api/social")) body = { workspaces: [business("ghumr", "GHUMR"), business("bazaar", "GHUMR Bazaar"), business("railzy", "Railzy")] };
    else if (url.startsWith("/api/creator")) body = creator();
    else if (url.startsWith("/api/calendar")) {
      const chosen = asked.get("workspace") ?? "all";
      body = {
        from: "2026-11-23", to: "2026-12-06", workspace: chosen, workspaces: SPACES.map((s) => ({ ...s, division: "business" })),
        items: chosen === "all" ? CALENDAR_ITEMS : CALENDAR_ITEMS.filter((i) => i.workspace === chosen),
      };
    } else if (url.startsWith("/api/workspaces/railzy/memory")) body = { ok: true, message: "Remembered." };
    else if (url.startsWith("/api/workspaces/railzy")) body = workspaceDoc("railzy", true);
    return { ok: true, status: 200, json: async () => body };
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const open = (path: string) => render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>);
const main = () => within(screen.getByRole("main"));

it("offers All Workspaces and the four workspaces, and remembers the choice", async () => {
  open("/workspaces");
  const select = (await screen.findByLabelText("Workspace")) as HTMLSelectElement;
  await waitFor(() => expect(select.options.length).toBe(5));
  expect([...select.options].map((o) => o.textContent)).toEqual(["All Workspaces", "GHUMR", "GHUMR Bazaar", "Railzy", "Explore The Unmapped"]);
  fireEvent.change(select, { target: { value: "railzy" } });
  expect(window.localStorage.getItem("ui.project")).toBe("railzy");
  await waitFor(() => expect(calls.some((c) => c.url.includes("/api/overview?project=railzy"))).toBe(true));
});

it("lists the workspace pages in the navigation", async () => {
  open("/");
  fireEvent.click(await screen.findByRole("button", { name: "Open menu" }));
  const nav = await screen.findByRole("navigation", { name: "Sections" });
  for (const label of ["Workspace Overview", "GHUMR", "GHUMR Bazaar", "Railzy", "Explore The Unmapped", "Business Social Media", "Personal Creator Studio"]) {
    expect(within(nav).getByRole("link", { name: label })).toBeTruthy();
  }
});

it("Business Social Media never shows the personal workspace, even when it is selected", async () => {
  window.localStorage.setItem("ui.project", "etu");
  open("/social");
  await main().findByText("Business Social Media");
  await main().findByText(/never appears here/);
  expect(main().queryByText(/Explore The Unmapped/)).toBeNull();
  fireEvent.click(main().getByRole("tab", { name: "Accounts" }));
  expect(main().getByText("GHUMR Bazaar")).toBeTruthy();
  expect(main().getByText("Railzy")).toBeTruthy();
  expect(main().queryByText(/Explore The Unmapped/)).toBeNull();
});

it("Personal Creator Studio shows the personal channel only", async () => {
  open("/creator");
  await main().findByText(/Short by 5 days/);
  fireEvent.click(main().getByRole("tab", { name: "Channels" }));
  expect(main().getByText("@ExploreTheUnmapped")).toBeTruthy();
  expect(main().queryByText(/GHUMR|Railzy/)).toBeNull();
});

it("the calendar filter shows one workspace's items and keeps unowned ones under All", async () => {
  open("/calendar");
  await main().findByText("Anarkali launch post");
  expect(main().getByText("Morning brief")).toBeTruthy();
  fireEvent.click(main().getByRole("button", { name: /Explore The Unmapped/ }));
  await main().findByText("Jaipur food reel");
  await waitFor(() => expect(main().queryByText("Anarkali launch post")).toBeNull());
  expect(main().queryByText("Morning brief")).toBeNull();
  expect(calls.some((c) => c.url.includes("workspace=etu"))).toBe(true);
});

it("hides daily routines by default and shows them from the remembered toggle", async () => {
  window.localStorage.removeItem("calendar.showRoutines");
  open("/calendar");
  await main().findByText("Anarkali launch post");
  expect(main().queryByText("Daily gym")).toBeNull();
  expect(main().getByText("Morning brief")).toBeTruthy();
  fireEvent.click(main().getByRole("button", { name: /Show routines/ }));
  await main().findByText("Daily gym");
  expect(window.localStorage.getItem("calendar.showRoutines")).toBe("1");
  window.localStorage.removeItem("calendar.showRoutines");
});

it("a workspace page shows the HTTP error and time when the site is down", async () => {
  open("/w/railzy");
  expect(await main().findByText(/down · HTTP 503 · 840 ms/)).toBeTruthy();
});

it("adds memory through the workspace endpoint", async () => {
  open("/w/railzy?tab=memory");
  fireEvent.change(await main().findByLabelText("Memory text"), { target: { value: "Use the sandbox" } });
  fireEvent.click(main().getByRole("button", { name: "Remember" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/api/workspaces/railzy/memory")).toBe(true));
  expect(calls.find((c) => c.method === "POST")?.body).toEqual({ kind: "note", text: "Use the sandbox" });
});

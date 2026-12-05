import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../app/App";
import fixture from "../fixtures/overview.json";
import type { AiModel, AiRegistry, AiUsage } from "../lib/types";
import { AgentModels } from "./ai/AgentModels";
import { Models } from "./ai/Models";
import { Health, Usage } from "./ai/Usage";

class Quiet {
  readyState = 1;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: (() => void) | null = null;
  addEventListener() {}
  close() {}
}

const model = (id: string, extra: Partial<AiModel> = {}): AiModel => ({
  ref: `nvidia:${id}`, provider: "nvidia", model_id: id, label: id, capabilities: ["chat"],
  price_in: null, price_out: null, enabled: true, timeout_s: null, context_tokens: null, pricing: "unpriced", free: false, chats: true, no_thinking: false, verified: null, ...extra,
});

const registry: AiRegistry = {
  kinds: ["openai-compatible"],
  capabilities: ["chat", "image"],
  limits: { max_models: 2, timeout_min: 10, timeout_max: 1800, timeout_default: 300 },
  providers: [{ id: "nvidia", name: "NVIDIA", kind: "openai-compatible", base_url: "https://x/v1", secret_name: "nvidia_api_key", enabled: true, talks: true, key: "stored", env_var: "" }],
  models: [model("a"), model("b"), model("c")],
  suggestions: {},
  employees: [{ key: "qa", name: "Quinn", title: "QA", models: ["nvidia:a"], usable: true }],
  shared_lists: [],
};

let calls: { method: string; url: string; body: unknown }[];

beforeEach(() => {
  calls = [];
  vi.stubGlobal("EventSource", Quiet);
  vi.stubGlobal("confirm", vi.fn(() => true));
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ method: init?.method ?? "GET", url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    let body: unknown = { talk: [] };
    if (url.includes("/api/overview")) body = fixture;
    else if (url.includes("/api/events")) body = { types: ["task.created"] };
    else if (url.startsWith("/api/approvals")) body = { pending: [], history: [] };
    else if (url.startsWith("/api/ai/usage")) body = { totals: { calls: 0, tokens: 0, cost_usd: 0 }, by_member: [], by_model: [], recent: [], health: [] };
    else if (url.startsWith("/api/ai/history")) body = { history: [{ id: 7, member: "qa", models: ["nvidia:b"], changed_at: "2026-12-05T10:00:00+00:00", source: "control center" }] };
    else if (url.startsWith("/api/ai")) body = registry;
    return { ok: true, status: 200, json: async () => body };
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("routes /approvals and /ai to their real pages, not the coming-next card", async () => {
  const first = render(<MemoryRouter initialEntries={["/approvals"]}><App /></MemoryRouter>);
  expect(await screen.findByText(/Nothing pending/)).toBeTruthy();
  expect(screen.queryByText("Coming next")).toBeNull();
  first.unmount();
  render(<MemoryRouter initialEntries={["/ai?tab=providers"]}><App /></MemoryRouter>);
  expect(await screen.findByText("Add a provider")).toBeTruthy();
  expect(screen.queryByText("Coming next")).toBeNull();
});

it("links the top-bar pill and the Command Center tile to approvals", async () => {
  render(<MemoryRouter><App /></MemoryRouter>);
  await screen.findByText("Pending Approval");
  const links = screen.getAllByRole("link").filter((a) => a.getAttribute("href") === "/approvals");
  expect(links.length).toBeGreaterThanOrEqual(2);
  expect(links.some((a) => a.textContent?.includes("Pending Approval"))).toBe(true);
  expect(links.some((a) => a.getAttribute("title") === "Waiting on you")).toBe(true);
});

it("saves an employee's list as the ordered, non-empty picks", async () => {
  const done = vi.fn();
  render(<AgentModels reg={registry} done={done} />);
  const selects = screen.getAllByRole("combobox");
  expect(selects).toHaveLength(2);
  fireEvent.change(selects[1], { target: { value: "nvidia:c" } });
  fireEvent.click(screen.getByText("Save list"));
  await waitFor(() => expect(done).toHaveBeenCalled());
  const post = calls.find((c) => c.method === "POST");
  expect(post?.url).toBe("/api/ai/employees/qa");
  expect(post?.body).toEqual({ models: ["nvidia:a", "nvidia:c"] });
});

it("shows a stored list longer than the limit in full and labels a removed model", () => {
  const long = { ...registry, employees: [{ ...registry.employees[0], models: ["nvidia:a", "nvidia:b", "nvidia:gone"] }] };
  render(<AgentModels reg={long} done={() => undefined} />);
  expect(screen.getAllByRole("combobox")).toHaveLength(3);
  expect(screen.getByText(/over the limit/)).toBeTruthy();
  expect(screen.getByText(/nvidia:gone \(removed from the registry\)/)).toBeTruthy();
});

it("asks before saving a shortened list and does not post when declined", async () => {
  vi.stubGlobal("confirm", vi.fn(() => false));
  const long = { ...registry, employees: [{ ...registry.employees[0], models: ["nvidia:a", "nvidia:b"] }] };
  render(<AgentModels reg={long} done={() => undefined} />);
  fireEvent.change(screen.getAllByRole("combobox")[1], { target: { value: "" } });
  fireEvent.click(screen.getByText("Save list"));
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(calls.some((c) => c.method === "POST")).toBe(false);
});

it("toggles a model once even when clicked twice quickly", async () => {
  const done = vi.fn();
  render(<Models reg={{ ...registry, models: [model("a")] }} done={done} />);
  const button = screen.getByText("Disable");
  fireEvent.click(button);
  fireEvent.click(button);
  await waitFor(() => expect(done).toHaveBeenCalled());
  const posts = calls.filter((c) => c.url === "/api/ai/models/enabled");
  expect(posts).toHaveLength(1);
  expect(posts[0].body).toEqual({ ref: "nvidia:a", enabled: false });
});

it("renders usage lines, attempts and health, with an unlisted-unknown model", () => {
  const usage: AiUsage = {
    totals: { calls: 3, tokens: 1500, cost_usd: 0.5 },
    by_member: [{ key: "qa", name: "Quinn", calls: 3, input_tokens: 1200, output_tokens: 300, cost_usd: 0.5 }],
    by_model: [],
    recent: [{ at: "2026-11-28T10:00:00Z", member: "qa", member_name: "Quinn", model: "nvidia:a", outcome: "failed", latency_ms: 2500, input_tokens: 10, output_tokens: 0, cost_usd: 0, priced: false, fallback_from: "", error: "boom" }],
    health: [
      { provider: "nvidia", model: "a", label: "a", enabled: true, timeout_s: 300, listed: null, last_outcome: "", last_at: "", last_ok_at: "", failures_last_hour: 0 },
      { provider: "nvidia", model: "b", label: "b", enabled: true, timeout_s: 300, listed: false, last_outcome: "timeout", last_at: "", last_ok_at: "", failures_last_hour: 4 },
    ],
  };
  render(<><Usage usage={usage} zone="UTC" /><Health rows={usage.health} /></>);
  expect(screen.getAllByText("Quinn", { selector: "td" })).toHaveLength(2);
  expect(screen.getAllByText("$0.5000").length).toBeGreaterThan(0);
  expect(screen.getByText("no price")).toBeTruthy();
  expect(screen.getByText("boom")).toBeTruthy();
  const rows = screen.getAllByRole("row");
  const a = rows.find((r) => r.textContent?.includes("nvidia:a") && r.textContent?.includes("unknown"));
  const b = rows.find((r) => r.textContent?.includes("nvidia:b"));
  expect(a).toBeTruthy();
  expect(within(b as HTMLElement).getByText("no")).toBeTruthy();
});

it("shows an active override with a clear button", async () => {
  const done = vi.fn();
  const held = { ...registry, employees: [{ ...registry.employees[0], override: { member: "qa", model: "nvidia:b", expires_at: "2026-12-05T14:00:00+00:00", set_at: "2026-12-05T12:00:00+00:00" } }] };
  render(<AgentModels reg={held} done={done} />);
  expect(screen.getByText(/Override: b until/)).toBeTruthy();
  fireEvent.click(screen.getByText("Clear override"));
  await waitFor(() => expect(done).toHaveBeenCalled());
  expect(calls.find((c) => c.method === "DELETE")?.url).toBe("/api/ai/overrides/qa");
});

it("loads a list's history when opened and restores a version", async () => {
  const done = vi.fn();
  render(<AgentModels reg={registry} done={done} />);
  fireEvent.click(screen.getByText("History"));
  fireEvent.click(await screen.findByText("Restore"));
  await waitFor(() => expect(done).toHaveBeenCalled());
  expect(calls.find((c) => c.method === "POST")?.url).toBe("/api/ai/history/7/restore");
});

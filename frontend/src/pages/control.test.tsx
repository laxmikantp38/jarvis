import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { sectionFor } from "../app/sections";
import type { AiRegistry, Approvals as ApprovalsData, LiveEvent } from "../lib/types";
import { AiControl } from "./AiControl";
import { Approvals } from "./Approvals";

let live: { lastEvent: LiveEvent | null; refresh: () => void; overview: null };
vi.mock("../lib/live", () => ({ useLive: () => live, ALL: "all" }));

const soon = new Date(Date.now() + 25 * 60000).toISOString();
const pending = (id: string, level = 2) => ({
  id, tool: "repo.push", action: `push ${id}`, target: "main", consequences: "history changes", level,
  requested_at: new Date().toISOString(), expires_at: soon, left_minutes: 25,
  job: { id: "j1", title: "Ship it", member: "engineer", member_name: "Ada", project: "ghumr" }, project: "ghumr",
});

let approvals: ApprovalsData;
let calls: { method: string; url: string }[];
let reply: (url: string, method: string) => { status: number; body: unknown } | null;

const registry: AiRegistry = {
  kinds: ["openai-compatible", "anthropic"],
  capabilities: ["chat", "image"],
  limits: { max_models: 4, timeout_min: 10, timeout_max: 1800, timeout_default: 300 },
  providers: [
    { id: "nvidia", name: "NVIDIA", kind: "openai-compatible", base_url: "https://x/v1", secret_name: "nvidia_api_key", enabled: true, talks: true, key: "env", env_var: "NVIDIA_API_KEY" },
    { id: "anthropic", name: "Anthropic", kind: "anthropic", base_url: "", secret_name: "anthropic_api_key", enabled: true, talks: true, key: "missing", env_var: "" },
  ],
  models: [],
  suggestions: {},
  employees: [], shared_lists: [],
};

beforeEach(() => {
  live = { lastEvent: null, refresh: vi.fn(), overview: null };
  approvals = { pending: [pending("a1")], history: [] };
  calls = [];
  reply = () => null;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, url });
    const custom = reply(url, method);
    const answer = custom ?? { status: 200, body: url.startsWith("/api/approvals") ? approvals : registry };
    return { ok: answer.status < 400, status: answer.status, json: async () => answer.body };
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("lists a pending approval with its target, level and job", async () => {
  render(<MemoryRouter><Approvals /></MemoryRouter>);
  expect(await screen.findByText("push a1")).toBeTruthy();
  expect(screen.getByText("L2")).toBeTruthy();
  expect(screen.getByText(/Ada's job "Ship it"/)).toBeTruthy();
  expect(screen.getByText(/Cannot be undone: history changes/)).toBeTruthy();
});

it("shows a new approval when the event stream reports one", async () => {
  const view = render(<MemoryRouter><Approvals /></MemoryRouter>);
  await screen.findByText("push a1");
  approvals = { pending: [pending("a1"), pending("a2", 3)], history: [] };
  live = { ...live, lastEvent: { id: 9, at: "", type: "approval.requested", member: "", job_id: "", project: "", data: {} } };
  view.rerender(<MemoryRouter><Approvals /></MemoryRouter>);
  expect(await screen.findByText("push a2")).toBeTruthy();
  expect(screen.getByText(/can only be approved here/)).toBeTruthy();
});

it("approving posts the decision and the decided request leaves the list", async () => {
  render(<MemoryRouter><Approvals /></MemoryRouter>);
  await screen.findByText("push a1");
  reply = (_url, method) => {
    if (method !== "POST") return null;
    approvals = { pending: [], history: [{ id: "a1", tool: "repo.push", action: "push a1", target: "main", level: 2, outcome: "granted", requested_at: "", decided_at: new Date().toISOString(), decided_by: "local-ui" }] };
    return { status: 200, body: { ok: true, message: "Approved: push a1 - carrying on with the job." } };
  };
  fireEvent.click(screen.getByText("Approve"));
  expect(await screen.findByText(/carrying on with the job/)).toBeTruthy();
  await waitFor(() => expect(screen.queryByText("Approve")).toBeNull());
  expect(calls.some((c) => c.method === "POST" && c.url === "/api/approvals/a1/approve")).toBe(true);
  expect(screen.getByText("approved")).toBeTruthy();
});

it("an expired request shows the server's message and the list refreshes", async () => {
  render(<MemoryRouter><Approvals /></MemoryRouter>);
  await screen.findByText("push a1");
  reply = (_url, method) => {
    if (method !== "POST") return null;
    approvals = { pending: [], history: [] };
    return { status: 409, body: { ok: false, message: "a1 expired at 10:30. Ask again if it still applies." } };
  };
  fireEvent.click(screen.getByText("Approve"));
  expect(await screen.findByText(/expired at 10:30/)).toBeTruthy();
  await waitFor(() => expect(screen.getByText(/Nothing pending/)).toBeTruthy());
});

it("shows a refusal under the add-provider form and keeps what was typed", async () => {
  render(<MemoryRouter initialEntries={["/ai?tab=providers"]}><AiControl /></MemoryRouter>);
  await screen.findByText("Add a provider");
  reply = (_url, method) =>
    method === "POST" ? { status: 400, body: { ok: false, message: "a provider called 'NVIDIA' already exists" } } : null;
  const name = screen.getByLabelText("Provider name") as HTMLInputElement;
  fireEvent.change(name, { target: { value: "NVIDIA" } });
  fireEvent.click(screen.getByText("Add provider"));
  expect((await screen.findByRole("alert")).textContent).toContain("already exists");
  expect(name.value).toBe("NVIDIA");
});

it("shows an environment key as such and turns store and forget off", async () => {
  render(<MemoryRouter initialEntries={["/ai?tab=providers"]}><AiControl /></MemoryRouter>);
  expect(await screen.findByText(/Key from environment variable NVIDIA_API_KEY/)).toBeTruthy();
  const forget = screen.getAllByText("Forget key")[0] as HTMLButtonElement;
  expect(forget.disabled).toBe(true);
  expect(forget.title).toContain("NVIDIA_API_KEY");
  // Only the provider whose key is not from the environment offers a key box.
  expect(screen.getAllByLabelText(/key \(write-only\)/)).toHaveLength(1);
});

it("clears the key box once the key is stored and never sends it to the page", async () => {
  render(<MemoryRouter initialEntries={["/ai?tab=providers"]}><AiControl /></MemoryRouter>);
  await screen.findByText("Add a provider");
  reply = (_url, method) => (method === "POST" ? { status: 200, body: { ok: true, message: "Key stored." } } : null);
  const box = screen.getByLabelText("Anthropic key (write-only)") as HTMLInputElement;
  fireEvent.change(box, { target: { value: "sk-secret-123" } });
  fireEvent.click(screen.getAllByText("Store key")[0]);
  expect(await screen.findByText("Key stored.")).toBeTruthy();
  expect(box.value).toBe("");
  expect(document.body.textContent).not.toContain("sk-secret-123");
});

it("treats the approvals page as its own breadcrumb section", () => {
  expect(sectionFor("/approvals")?.label).toBe("Approvals");
  expect(sectionFor("/ai")?.label).toBe("AI Control Center");
});

it("asks before an L3 approval and posts nothing when declined", async () => {
  approvals = { pending: [pending("h1", 3)], history: [] };
  const ask = vi.fn(() => false);
  vi.stubGlobal("confirm", ask);
  render(<MemoryRouter><Approvals /></MemoryRouter>);
  await screen.findByText("push h1");
  fireEvent.click(screen.getByText("Approve"));
  expect(ask).toHaveBeenCalled();
  expect(calls.some((c) => c.method === "POST")).toBe(false);
});

it("shows an expired request as expired with both buttons off", async () => {
  approvals = { pending: [{ ...pending("e1"), expires_at: new Date(Date.now() - 5 * 60000).toISOString() }], history: [] };
  render(<MemoryRouter><Approvals /></MemoryRouter>);
  await screen.findByText("push e1");
  expect(screen.getByText("expired")).toBeTruthy();
  expect((screen.getByText("Approve") as HTMLButtonElement).disabled).toBe(true);
  expect((screen.getByText("Deny") as HTMLButtonElement).disabled).toBe(true);
});

it("says Loading before the first answer and unavailable when it fails", async () => {
  reply = (url) => (url.startsWith("/api/approvals") ? { status: 500, body: {} } : null);
  render(<MemoryRouter><Approvals /></MemoryRouter>);
  expect(screen.getByText("Loading...")).toBeTruthy();
  expect(screen.queryByText(/Nothing waiting/)).toBeNull();
  expect(await screen.findByText("Approvals unavailable")).toBeTruthy();
});

it("opens the action log and the tool permissions tabs", async () => {
  reply = (url) => {
    if (url === "/api/approvals/actions")
      return { status: 200, body: { actions: [{ id: "x", at: new Date().toISOString(), tool: "repo.push", level: 2, result: "succeeded", detail: "main", authorised_by: "local-ui" }] } };
    if (url === "/api/approvals/tools")
      return { status: 200, body: { tools: [{ name: "files.delete", capability: "delete a file", side_effects: "gone", level: 3, level_name: "destructive or irreversible", needs_approval: true, enabled: true }] } };
    return null;
  };
  render(<MemoryRouter><Approvals /></MemoryRouter>);
  fireEvent.click(screen.getByRole("tab", { name: "Action log" }));
  expect(await screen.findByText("repo.push")).toBeTruthy();
  expect(screen.getByText("local-ui")).toBeTruthy();
  fireEvent.click(screen.getByRole("tab", { name: "Tool permissions" }));
  expect(await screen.findByText("files.delete")).toBeTruthy();
  expect(screen.getByText("needs approval")).toBeTruthy();
});

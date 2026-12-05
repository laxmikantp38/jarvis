import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { AiRegistry, EvalCompare, EvalRunSummary, ProviderHealthRow } from "../lib/types";
import type { BoardJob } from "../lib/workTypes";
import { Evaluations, newestPerModel } from "../pages/ai/Evaluations";
import { ModelPicker } from "./ModelPicker";
import { ProviderHealth } from "./ProviderHealth";
import { QueueCard, queueCounts } from "./QueueCard";

type Answer = { status: number; body: unknown };
let calls: { method: string; url: string; body: string }[];
let route: (url: string, method: string, body: string) => Answer;

beforeEach(() => {
  calls = [];
  route = () => ({ status: 404, body: {} });
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? init.body : "";
    calls.push({ method, url, body });
    const answer = route(url, method, body);
    return { ok: answer.status < 400, status: answer.status, json: async () => answer.body };
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const inRouter = (node: React.ReactNode) => render(<MemoryRouter>{node}</MemoryRouter>);

// --- Providers card -------------------------------------------------------------------

const provider = (over: Partial<ProviderHealthRow>): ProviderHealthRow => ({
  id: "nvidia", name: "NVIDIA", enabled: true, usable: [{ ref: "nvidia:kimi", label: "Kimi" }],
  ok: 4, failed: 1, avg_latency_ms: 1500, cooling: [], problem: "", last_error: "", ...over,
});

it("lists each provider with ok and failed calls, latency, cooling models and no credits", async () => {
  route = (url) => url === "/api/ai/provider-health"
    ? { status: 200, body: { providers: [
      provider({ cooling: [{ ref: "nvidia:kimi", label: "Kimi", until: "2026-12-05T09:40:00Z" }] }),
      provider({ id: "openai", name: "OpenAI", ok: 0, failed: 2, avg_latency_ms: null, problem: "no credits", usable: [] }),
    ] } }
    : { status: 404, body: {} };
  inRouter(<ProviderHealth cue={null} zone="UTC" />);
  const nvidia = await screen.findByLabelText("Provider NVIDIA");
  expect(within(nvidia).getByText("4 ok")).toBeTruthy();
  expect(within(nvidia).getByText("1 failed")).toBeTruthy();
  expect(within(nvidia).getByText("avg 1.5s")).toBeTruthy();
  expect(within(nvidia).getByText("Kimi cooling until 09:40")).toBeTruthy();
  const openai = screen.getByLabelText("Provider OpenAI");
  expect(within(openai).getByText("no credits")).toBeTruthy();
  expect(within(openai).getByText("No usable model")).toBeTruthy();
});

it("says when provider health cannot be read", async () => {
  route = () => ({ status: 503, body: {} });
  inRouter(<ProviderHealth cue={null} zone="UTC" />);
  expect((await screen.findByRole("alert")).textContent).toMatch(/not available/);
});

// --- Queue card -----------------------------------------------------------------------

const job = (id: string, status: string, over: Partial<BoardJob> = {}): BoardJob => ({
  id, title: `Job ${id}`, brief: "", status, open: true, member: "qa", member_name: "Ananya", initials: "AI",
  colour: "", project: "ghumr", project_name: "GHUMR", priority: "normal", deadline: "", overdue: false,
  steps: 0, step_budget: 0, attempt: 1, retry_of: "", parent: "", depends_on: [], expected_output: "",
  created_at: `2026-12-05T08:0${id}:00Z`, started_at: "", finished_at: "", result: "", ...over,
} as BoardJob);

it("counts running, queued, waiting on the owner and failed today", () => {
  const now = Date.parse("2026-12-05T12:00:00Z");
  const counts = queueCounts([
    job("1", "in_progress"), job("2", "assigned"), job("3", "created"), job("4", "waiting_approval"),
    job("5", "failed", { finished_at: "2026-12-05T10:00:00Z" }),
    job("6", "failed", { finished_at: "2026-12-04T10:00:00Z" }),
  ], "UTC", now);
  expect(counts).toEqual({ running: 1, queued: 2, waiting: 1, failed: 1 });
});

it("shows the counts and the newest five jobs, linked to the Activity log", async () => {
  const jobs = ["1", "2", "3", "4", "5", "6"].map((id) => job(id, id === "1" ? "in_progress" : "assigned"));
  route = (url) => url.startsWith("/api/tasks/board") ? { status: 200, body: { jobs, zone: "UTC" } } : { status: 404, body: {} };
  inRouter(<QueueCard cue={0} zone="UTC" />);
  expect(await screen.findByText("Job 6")).toBeTruthy();
  expect(screen.queryByText("Job 1")).toBeNull(); // the oldest of six is left out
  expect(screen.getByText("Running").previousSibling?.textContent).toBe("1");
  expect(screen.getByText("Queued").previousSibling?.textContent).toBe("5");
  expect(screen.getByText("Activity log").getAttribute("href")).toBe("/activity");
  expect(calls.some((c) => c.url === "/api/tasks/board?project=all")).toBe(true);
});

// --- Chat model picker ----------------------------------------------------------------

const registry = (override: AiRegistry["employees"][number]["override"] = null): AiRegistry => ({
  kinds: [], capabilities: [], limits: { max_models: 4, timeout_min: 10, timeout_max: 1800, timeout_default: 300 },
  providers: [
    { id: "nvidia", name: "NVIDIA", kind: "openai-compatible", base_url: "", secret_name: "", enabled: true, talks: true, key: "env", env_var: "" },
    { id: "groq", name: "Groq", kind: "openai-compatible", base_url: "", secret_name: "", enabled: true, talks: true, key: "stored", env_var: "" },
    { id: "openai", name: "OpenAI", kind: "openai-compatible", base_url: "", secret_name: "", enabled: true, talks: true, key: "missing", env_var: "" },
  ],
  models: [
    { ref: "nvidia:kimi", provider: "nvidia", model_id: "kimi", label: "Kimi" },
    { ref: "groq:llama", provider: "groq", model_id: "llama", label: "Llama" },
    { ref: "openai:gpt", provider: "openai", model_id: "gpt", label: "GPT" },
  ].map((m) => ({ ...m, capabilities: ["chat"], price_in: null, price_out: null, enabled: true, timeout_s: null, context_tokens: null, pricing: "unpriced" as const, free: false, chats: true, no_thinking: false, verified: null })),
  suggestions: {},
  employees: [{ key: "marketing", name: "Meera", title: "Marketing", models: ["nvidia:kimi"], usable: true, override }],
  shared_lists: [],
});

it("shows the saved first model, offers usable models only, and picking one sets a 2h override", async () => {
  const later = new Date(Date.now() + 2 * 3600_000).toISOString();
  let current = registry();
  route = (url, method) => {
    if (url === "/api/command" && method === "POST") {
      current = registry({ member: "marketing", model: "groq:llama", expires_at: later, set_at: "" });
      return { status: 200, body: { ok: true, lines: ["Meera will use Llama first"], job: "" } };
    }
    return url === "/api/ai" ? { status: 200, body: current } : { status: 404, body: {} };
  };
  render(<ModelPicker member="marketing" zone="UTC" />);
  const select = (await screen.findByLabelText("Model for Meera")) as HTMLSelectElement;
  expect(select.value).toBe("auto");
  expect(screen.getByText("Auto (Kimi)")).toBeTruthy();
  expect(screen.queryByText(/GPT/)).toBeNull(); // no key, so not offered
  fireEvent.change(select, { target: { value: "groq:llama" } });
  await waitFor(() => expect(screen.getByRole("status").textContent).toMatch(/^until \d\d:\d\d$/));
  const sent = calls.find((c) => c.url === "/api/command");
  expect(JSON.parse(sent!.body)).toEqual({ text: "/model marketing groq:llama for 2h" });
  expect(select.value).toBe("groq:llama");
});

it("shows the reply inline when the switch is refused, and Auto clears an override", async () => {
  const later = new Date(Date.now() + 3600_000).toISOString();
  let current = registry({ member: "marketing", model: "nvidia:kimi", expires_at: later, set_at: "" });
  route = (url, method) => {
    if (url === "/api/command") return { status: 200, body: { ok: true, lines: ["Llama is switched off."], job: "" } };
    if (url === "/api/ai/overrides/marketing" && method === "DELETE") {
      current = registry();
      return { status: 200, body: { ok: true, message: "Back on the saved list." } };
    }
    return url === "/api/ai" ? { status: 200, body: current } : { status: 404, body: {} };
  };
  render(<ModelPicker member="marketing" zone="UTC" />);
  const select = (await screen.findByLabelText("Model for Meera")) as HTMLSelectElement;
  fireEvent.change(select, { target: { value: "groq:llama" } });
  expect((await screen.findByRole("alert")).textContent).toBe("Llama is switched off.");
  fireEvent.change(select, { target: { value: "auto" } });
  await waitFor(() => expect(screen.queryByRole("status")).toBeNull());
  expect(calls.some((c) => c.method === "DELETE" && c.url === "/api/ai/overrides/marketing")).toBe(true);
});

// --- Evaluations tab ------------------------------------------------------------------

const run = (file: string, label: string, model: string, started: string): EvalRunSummary => ({
  label, file, model, started_at: started, partial: false, cases: 10, pass_rate: 0.8,
});

const stats = (rate: number) => ({
  cases: 10, passed: rate * 10, pass_rate: rate, avg_latency_s: 2.5, input_tokens: 100, output_tokens: 50,
  tokens: 150, cost_usd: 0, cost: "free", tool_cases: 4, tool_ok: 3, tool_rate: 0.75, errors: 0, fallbacks: 0,
});

it("marks the newest run per model", () => {
  const newest = newestPerModel([
    run("b.json", "bench:groq/2", "groq:llama", "2026-12-05T10:00:00Z"),
    run("a.json", "bench:groq/1", "groq:llama", "2026-12-04T10:00:00Z"),
    run("c.json", "base", "", "2026-12-03T10:00:00Z"),
  ]);
  expect([...newest].sort()).toEqual(["b.json", "c.json"]);
});

it("says so when there are no runs", async () => {
  route = (url) => url === "/api/eval/runs" ? { status: 200, body: { runs: [] } } : { status: 404, body: {} };
  render(<Evaluations zone="UTC" />);
  expect(await screen.findByText(/No evaluation runs yet/)).toBeTruthy();
});

it("compares the chosen runs per category and overall, with encoded names", async () => {
  const runs = [
    run("2026-12-05_bench%3Agroq.json", "bench:groq/llama", "groq:llama", "2026-12-05T10:00:00Z"),
    run("2026-12-04_bench.json", "bench:nvidia", "nvidia:kimi", "2026-12-04T10:00:00Z"),
    run("2026-12-03_base.json", "base", "", "2026-12-03T10:00:00Z"),
  ];
  const compared: EvalCompare = {
    runs: runs.slice(0, 2).map((r) => ({ label: r.label, model: r.model, started_at: r.started_at, partial: false, allow_fallback: false })),
    overall: [stats(0.9), stats(0.6)],
    by_category: { coding: [stats(1), null] },
  };
  route = (url) => {
    if (url === "/api/eval/runs") return { status: 200, body: { runs } };
    if (url.startsWith("/api/eval/compare")) return { status: 200, body: { ok: true, ...compared } };
    return { status: 404, body: {} };
  };
  render(<Evaluations zone="UTC" />);
  fireEvent.click(await screen.findByLabelText("Compare bench:groq/llama"));
  expect(screen.getByText(/Choose 1 more run/)).toBeTruthy();
  fireEvent.click(screen.getByLabelText("Compare bench:nvidia"));
  expect(await screen.findByText("Overall")).toBeTruthy();
  expect(screen.getByText("coding")).toBeTruthy();
  expect(screen.getByText("90%")).toBeTruthy();
  expect(screen.getByText("no cases in this run")).toBeTruthy();
  const asked = calls.find((c) => c.url.startsWith("/api/eval/compare"))!.url;
  expect(asked).toBe("/api/eval/compare?labels=2026-12-05_bench%253Agroq.json,2026-12-04_bench.json");
});

it("says so when a chosen run is missing", async () => {
  const runs = [run("a.json", "a", "x:a", "2026-12-05T10:00:00Z"), run("b.json", "b", "x:b", "2026-12-04T10:00:00Z")];
  route = (url) => url === "/api/eval/runs" ? { status: 200, body: { runs } } : { status: 404, body: { ok: false } };
  render(<Evaluations zone="UTC" />);
  fireEvent.click(await screen.findByLabelText("Compare a"));
  fireEvent.click(screen.getByLabelText("Compare b"));
  expect((await screen.findByRole("alert")).textContent).toMatch(/missing/);
});

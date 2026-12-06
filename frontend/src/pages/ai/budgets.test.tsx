import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { AiBudgets } from "../../lib/types";
import { Budgets } from "./Budgets";

let data: AiBudgets;
let calls: { method: string; url: string; body: unknown }[];

const spend = {
  month: "2026-12", spent_usd: 10.5, eval_usd: 0.5,
  by_provider: [{ key: "openai", spent_usd: 10.5, eval_usd: 0.5 }],
  by_model: [], by_member: [], by_workspace: [{ key: "ghumr", spent_usd: 4, eval_usd: 0 }],
};

beforeEach(() => {
  data = {
    available: true,
    free_only: false,
    month: "2026-12",
    budgets: [
      { id: 1, scope: "provider", key: "openai", name: "OpenAI", limit_usd: 10, alert_pct: 80, spent_usd: 10.5, eval_usd: 0.5, pct: 105, state: "reached" },
    ],
    spend,
    choices: { provider: [{ key: "openai", name: "OpenAI" }, { key: "nvidia", name: "NVIDIA" }] },
  };
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    const body = method === "GET" ? data : { ok: true, message: "Saved." };
    return { ok: true, status: 200, json: async () => body };
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("lists a budget with its spend bar, state and the month's spend", async () => {
  render(<Budgets done={() => undefined} />);
  expect(await screen.findByText("limit reached")).toBeTruthy();
  expect(screen.getByText(/\$10.50 of \$10.00 \(105%\)/)).toBeTruthy();
  expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("100");
  expect(screen.getByText("By workspace")).toBeTruthy();
  expect(screen.getByText("ghumr")).toBeTruthy();
});

it("adds a budget for a chosen provider", async () => {
  render(<Budgets done={() => undefined} />);
  await screen.findByText("limit reached");
  fireEvent.change(screen.getByLabelText("Applies to"), { target: { value: "nvidia" } });
  fireEvent.change(screen.getByLabelText("Monthly limit in USD"), { target: { value: "5" } });
  fireEvent.click(screen.getByText("Save budget"));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/api/ai/budgets")).toBe(true));
  const post = calls.find((c) => c.method === "POST")!;
  expect(post.body).toEqual({ scope: "provider", key: "nvidia", limit_usd: "5", alert_pct: "80" });
});

it("removes a budget and flips free-only mode", async () => {
  vi.stubGlobal("confirm", () => true);
  render(<Budgets done={() => undefined} />);
  await screen.findByText("limit reached");
  fireEvent.click(screen.getByText("Remove"));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url === "/api/ai/budgets/1")).toBe(true));
  fireEvent.click(screen.getByRole("switch", { name: "Free-only mode" }));
  await waitFor(() => expect(calls.some((c) => c.url === "/api/ai/budgets/free-only")).toBe(true));
  expect(calls.find((c) => c.url === "/api/ai/budgets/free-only")!.body).toEqual({ on: true });
});

it("says so when there are no budgets yet", async () => {
  data = { ...data, budgets: [] };
  render(<Budgets done={() => undefined} />);
  expect(await screen.findByText(/No budgets yet/)).toBeTruthy();
});

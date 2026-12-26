import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { GrowthDoc, GrowthReport } from "../lib/growth";
import { Growth } from "./reports/Growth";

const report = (over: Partial<GrowthReport> = {}): GrowthReport => ({
  kind: "daily", generated_at: "2026-12-14T09:00:00+05:30", period: { from: "2026-12-13", to: "2026-12-13" },
  available: true, reason: "", metrics: { revenue: "Rs 6,372.00", "orders.counted": "5" },
  products: { top: [{ title: "Block Print Kurta", units: 2, sales_ex_tax: "Rs 1,800.00" }], bottom: [] },
  margin: { contribution: "Rs 1,044.56 (estimated)", contribution_pct: "17.2%", contribution_basis: "estimated" },
  cautions: ["Too few orders to judge"], gaps: ["visit-to-order conversion is not available"], text: "",
  ...over,
});

const doc = (over: Partial<GrowthDoc> = {}): GrowthDoc => ({
  ok: true, daily: report(), weekly: null,
  recommendations: [{
    id: "ab12cd34", kind: "checkout", title: "Find why checkouts leak", action: "Read the failure reasons",
    evidence: [{ metric: "funnel.placed_pct", label: "Checkout to order rate", value: "35.7%", basis: "actual" }],
    expected_effect: "More paid orders", risk: "Low", cost: "0", status: "proposed", delegate_to: "", data_gaps: [], job_id: "",
  }],
  budget: { ceiling: "1,000", spent: "0.00", remaining: "1,000.00", paid_ads: "disabled" }, entries: [],
  ...over,
});

let calls: { method: string; url: string }[];
let current: GrowthDoc;

beforeEach(() => {
  calls = [];
  current = doc();
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ method: init?.method ?? "GET", url });
    return { ok: true, status: 200, json: async () => (url === "/api/growth" ? current : { ok: true, message: "Done." }) };
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("shows the numbers with their tags, the gaps, the evidence and that paid ads are off", async () => {
  render(<Growth />);
  expect(await screen.findByText("Rs 6,372.00")).toBeTruthy();
  expect(screen.getByText("estimated")).toBeTruthy();
  expect(screen.getByText("Too few orders to judge")).toBeTruthy();
  expect(screen.getByText(/Evidence: Checkout to order rate 35.7%/)).toBeTruthy();
  expect(screen.getByText(/Paid advertising: disabled/)).toBeTruthy();
  expect(screen.getByText(/No report yet/)).toBeTruthy();
});

it("says data is unavailable instead of showing numbers", async () => {
  current = doc({ daily: report({ available: false, reason: "the server says the Business API is not configured yet (503)", metrics: {} }) });
  render(<Growth />);
  expect(await screen.findByText(/Data unavailable: the server says/)).toBeTruthy();
  expect(screen.queryByText("Orders counted")).toBeNull();
});

it("sends an approve decision for a recommendation", async () => {
  render(<Growth />);
  fireEvent.click(await screen.findByText("Approve"));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/api/growth/recommendations/ab12cd34/approve")).toBe(true));
});

it("shows traffic and search as estimated and thin, and says plainly when Google is not connected", async () => {
  const web = {
    connected: true, ga4_ok: true, search_ok: true, ga4_period: "a to b", search_period: "c to d",
    sessions: 1210, users: 1000, channels: [{ source_medium: "google / organic", sessions: 540, users: 470, share: "44.6%" }],
    landing: [], funnel: [{ event: "view_item", label: "Viewed a product", count: 300, drop: null }],
    conversion: { pct: "0.41%", basis: "estimated", orders: 5, thin: true },
    queries: [{ key: "anarkali set online", clicks: 12, impressions: 900, ctr: "1.33%", position: "11.4" }],
    pages: [], low_ctr_pages: [], opportunities: [], cautions: [], data_quality: "GA only sees consenting visitors.",
  };
  current = doc({ daily: report({ web }) });
  render(<Growth />);
  expect((await screen.findAllByText("estimated")).length).toBeGreaterThan(1);
  expect(screen.getByText(/too thin to judge/)).toBeTruthy();
  expect(screen.getByText(/anarkali set online: 12 clicks/)).toBeTruthy();
  cleanup();
  current = doc({ daily: report({ web: null }) });
  render(<Growth />);
  expect(await screen.findByText(/Traffic and search are not connected/)).toBeTruthy();
});

it("shows Kabir's portrait and title at the top of the Growth tab", async () => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => ({
    ok: true, status: 200,
    json: async () => url === "/api/growth" ? current : url === "/api/team" ? { members: [{ key: "growth", name: "Kabir", title: "Chief Growth Officer", initials: "K", colour: "#35d0c0", photo: "" }] } : {},
  })));
  render(<Growth />);
  const head = await screen.findByTestId("growth-owner");
  expect(head.textContent).toContain("Kabir");
  expect(head.textContent).toContain("Chief Growth Officer");
  expect(head.querySelector("img")?.getAttribute("src")).toContain("growth.webp");
});

it("shows today's reels and where the plan stands", async () => {
  current = doc({ reels: { lead: "growth", target: 4, made: 3, sent: 2, published: 1, plan: "waiting" } });
  render(<Growth />);
  const line = await screen.findByTestId("todays-reels");
  expect(line.textContent).toContain("target 4, made 3, sent for approval 2, published 1");
  expect(line.textContent).toContain("Plan: waiting on you");
});

it("shows no reels line when the lead run is not set up", async () => {
  render(<Growth />);
  await screen.findByText("Rs 6,372.00");
  expect(screen.queryByTestId("todays-reels")).toBeNull();
});

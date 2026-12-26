import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { Chiku } from "./Chiku";
import { sectionFor, MODULE_NAV } from "../app/sections";

const ID = "ghumr-romansilk-test-2026-12-23";
const job = (over: Record<string, unknown> = {}) => ({
  job_id: ID, product: { name: "Romansilk Anarkali", price_inr: 1979, sizes: ["XS", "S", "M", "L", "XL", "XXL"], url: "https://ghumr.in/p/romansilk" },
  status: "awaiting_approval", platforms: ["instagram", "facebook", "youtube"], created_at: "2026-12-23T10:00:00+05:30",
  approval: { id: "ap1", state: "pending" }, urls: {}, error: "", music: { chosen: "bollywood/romantic-1.mp3", reason: "matched romantic" }, mode: "test", pin_comment: "manual_required",
  ...over,
});
const detail = {
  ...job(), caption_instagram: "IG caption here", caption_facebook: "FB caption here", first_comment: "",
  final_video: `/api/chiku/jobs/${ID}/video`,
  result: { status: "awaiting_approval", platforms: { instagram: { url: "https://ig/p/1", comment: { comment_id: "c1", comment_text: "Shop here https://ghumr.in/p/romansilk", status: "posted", pin_comment: "manual_required" }, story: { status: "posted", reason: "" } }, youtube: { story: { status: "manual_required", reason: "no stories on YouTube" } } } },
  job: {},
};
const music = {
  folder: "D:\\assets\\music", total: 3,
  groups: [{ name: "bollywood", count: 2, tracks: ["romantic-1.mp3", "festive.mp3"] }, { name: "(root)", count: 1, tracks: ["x.mp3"] }],
  jobs: [{ job_id: ID, suggested: { type: "bollywood", mood: "festive romantic", keywords: ["festive"] }, chosen: "bollywood/romantic-1.mp3", why: "matched romantic keyword" }],
};
const status = (over: Record<string, unknown> = {}) => ({
  assistant: { running: true }, bridge: { running: true, url: "http://127.0.0.1:8765", detail: "ok" },
  tailscale: { serve_running: true, url: "https://x.ts.net", detail: "serving" }, telegram: { connected: true }, publish_mode: "test", ...over,
});

let jobs: unknown[]; let st: unknown; let posts: string[]; let post: { ok: boolean; body: unknown }; let missing: boolean;

beforeEach(() => {
  jobs = [job()]; st = status(); posts = []; post = { ok: true, body: { ok: true, message: "New song picked" } }; missing = false;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") { posts.push(url); return { ok: post.ok, status: post.ok ? 200 : 500, json: async () => post.body }; }
    if (missing) return { ok: false, status: 404, json: async () => ({}) };
    const body = url.endsWith("/status") ? st : url.endsWith("/music") ? music : url.endsWith("/jobs") ? { jobs } : detail;
    return { ok: true, status: 200, json: async () => body };
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });

const show = () => render(<MemoryRouter><Chiku /></MemoryRouter>);

it("shows every status pill and test mode prominently", async () => {
  show();
  await screen.findByText(/TEST MODE: nothing publishes publicly/);
  for (const k of ["Assistant", "Bridge", "Tailscale Serve", "Telegram"]) expect(screen.getByTestId(`pill-${k}`).dataset.tone).toBe("ok");
});

it("shows red pills and live mode in a warning colour", async () => {
  st = status({ assistant: { running: true }, bridge: { running: false }, tailscale: { serve_running: false }, telegram: { connected: false }, publish_mode: "live" });
  show();
  await screen.findByText(/LIVE MODE/);
  expect(screen.getByTestId("pill-Bridge").dataset.tone).toBe("bad");
  expect(screen.getByTestId("pill-Telegram").dataset.tone).toBe("bad");
  expect(screen.getByTestId("publish-mode").className).toContain("text-warn");
});

it("lists jobs with product, price, status and approval state", async () => {
  show();
  const row = await screen.findByTestId("job-row");
  expect(row.textContent).toContain(ID);
  expect(row.textContent).toContain("Romansilk Anarkali");
  expect(row.textContent).toContain("1,979");
  expect(row.textContent).toContain("awaiting_approval");
  expect(row.textContent).toContain("Telegram approval: pending");
});

it("auto-refreshes about every 5 seconds", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  show();
  await screen.findByTestId("job-row");
  jobs = [job({ status: "published", urls: { instagram: "https://ig/p/1" } })];
  await act(async () => { await vi.advanceTimersByTimeAsync(5200); });
  await waitFor(() => expect(screen.getByTestId("job-row").textContent).toContain("published"));
});

it("opens details with captions, preview, first comment, pin note and copy", async () => {
  const write = vi.fn(async () => undefined);
  Object.assign(navigator, { clipboard: { writeText: write } });
  show();
  fireEvent.click(await screen.findByLabelText(`Open ${ID}`));
  await screen.findByText("IG caption here");
  expect(screen.getByText("FB caption here")).toBeTruthy();
  expect((screen.getByTestId("final-preview") as HTMLVideoElement).getAttribute("src")).toBe(`/api/chiku/jobs/${ID}/video`);
  expect(screen.getByTestId("first-comments").textContent).toContain("Shop here https://ghumr.in");
  expect(screen.getByTestId("pin-note").textContent).toContain("Pin this comment manually");
  expect(screen.getByText(/youtube: manual_required/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Copy" }));
  expect(write).toHaveBeenCalledWith("Shop here https://ghumr.in/p/romansilk");
  expect(document.querySelector("details pre")?.textContent).toContain('"awaiting_approval"');
});

it("shows empty and unavailable states", async () => {
  jobs = [];
  show();
  await screen.findByText("No Chiku jobs yet");
  cleanup();
  missing = true;
  show();
  await waitFor(() => expect(screen.getAllByText(/not available yet/).length).toBeGreaterThan(0));
});

it("renders music groups, suggestion, chosen song and why", async () => {
  show();
  fireEvent.click(await screen.findByRole("tab", { name: "Music" }));
  await screen.findByTestId("music-total");
  expect(screen.getByTestId("music-total").textContent).toBe("3 songs");
  expect(screen.getByText("bollywood (2)")).toBeTruthy();
  const row = screen.getByTestId("music-job");
  expect(row.textContent).toContain("festive romantic");
  expect(row.textContent).toContain("bollywood/romantic-1.mp3");
  expect(row.textContent).toContain("matched romantic keyword");
});

it("reshuffle confirms, posts and shows the message", async () => {
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
  show();
  fireEvent.click(await screen.findByRole("tab", { name: "Music" }));
  const button = await screen.findByRole("button", { name: "Reshuffle music" });
  await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(button);
  expect(confirm).toHaveBeenCalledWith(expect.stringContaining("Nothing is published."));
  await screen.findByText("New song picked");
  expect(posts).toEqual([`/api/chiku/jobs/${ID}/reshuffle`]);
});

it("reshuffle is disabled unless awaiting approval, and reports failures", async () => {
  jobs = [job({ status: "published" })];
  show();
  fireEvent.click(await screen.findByRole("tab", { name: "Music" }));
  const button = await screen.findByRole("button", { name: "Reshuffle music" });
  await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(true));
  cleanup();
  jobs = [job()]; post = { ok: false, body: { ok: false, message: "no music" } };
  vi.spyOn(window, "confirm").mockReturnValue(true);
  show();
  fireEvent.click(await screen.findByRole("tab", { name: "Music" }));
  const b2 = await screen.findByRole("button", { name: "Reshuffle music" });
  await waitFor(() => expect((b2 as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(b2);
  await screen.findByText(/Could not reshuffle: no music/);
});

it("is in the navigation", () => {
  expect(MODULE_NAV.some((s) => s.path === "chiku" && s.label === "Chiku Jobs")).toBe(true);
  expect(sectionFor("/chiku")?.label).toBe("Chiku Jobs");
});

it("shows the brief on a job row and the briefs still waiting for Chiku", async () => {
  jobs = [job({ brief: { brief_id: "gb-1", job_id: ID, revision: 2, status: "returned", feedback: "brighter first frame" } })];
  const body = { jobs, briefs: [{ brief_id: "gb-2", job_id: "gb-2", revision: 1, status: "open", product: "Silk Saree", feedback: "" }] };
  (fetch as unknown as ReturnType<typeof vi.fn>).mockImplementation(async (url: string) => ({
    ok: true, status: 200, json: async () => (url.endsWith("/jobs") ? body : url.endsWith("/status") ? st : music),
  }));
  show();
  const line = await screen.findByTestId("brief-line");
  expect(line.textContent).toContain("revision 2");
  expect(line.textContent).toContain("Kabir: brighter first frame");
  expect(screen.getByTestId("waiting-briefs").textContent).toContain("waiting for Chiku");
});

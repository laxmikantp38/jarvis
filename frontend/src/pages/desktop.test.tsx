import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { sectionFor } from "../app/sections";
import { ComputerActivity } from "../components/ComputerActivity";
import { Desktop } from "./Desktop";

const PAGE = {
  enabled: true,
  held: "",
  running: [{ tool: "media.play", target: "songs 2011", source: "voice-app", seconds: 2 }],
  recent: [{ id: "a1", at: "2026-12-27T10:00:00Z", tool: "desktop.open", status: "unverified", evidence: "no window seen", took_ms: 5200 }],
  capabilities: [{ label: "Screenshot", available: true, note: "" }],
  folders: ["D:/projects"],
};

const answer = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("shows the switch, what runs, the last actions and posts the switch and Stop", async () => {
  const fetched = vi.spyOn(globalThis, "fetch").mockImplementation(async (_url, init) => answer(init?.method === "POST" ? { ok: true, message: "Done." } : PAGE));
  render(<MemoryRouter><Desktop /></MemoryRouter>);
  await waitFor(() => expect(screen.getByText("no window seen")).toBeTruthy());
  expect(screen.getByText("songs 2011")).toBeTruthy();
  expect(screen.getByText("unverified")).toBeTruthy();
  expect(screen.getByText("D:/projects")).toBeTruthy();
  fireEvent.click(screen.getByRole("switch", { name: "Computer control" }));
  await waitFor(() => expect(fetched.mock.calls.some(([url, init]) => url === "/api/computer/switch" && (init as RequestInit).body === '{"on":false}')).toBe(true));
  fireEvent.click(screen.getByRole("button", { name: "Stop" }));
  await waitFor(() => expect(fetched.mock.calls.some(([url]) => url === "/api/computer/stop")).toBe(true));
});

it("shows computer control in the header as ready, acting or off, with words", async () => {
  const chip = () => screen.getByTestId("computer-activity");
  const fetched = vi.spyOn(globalThis, "fetch").mockResolvedValue(answer({ enabled: true, held: "", running: [] }));
  render(<MemoryRouter><ComputerActivity /></MemoryRouter>);
  await waitFor(() => expect(chip().textContent).toBe("ControlReady"));
  cleanup();
  fetched.mockResolvedValue(answer({ enabled: true, held: "", running: PAGE.running }));
  render(<MemoryRouter><ComputerActivity /></MemoryRouter>);
  await waitFor(() => expect(chip().textContent).toBe("ControlActing"));
  fireEvent.click(chip());
  expect(screen.getByRole("dialog").textContent).toContain("Play: songs 2011");
  cleanup();
  fetched.mockResolvedValue(answer({ enabled: false, held: "", running: [] }));
  render(<MemoryRouter><ComputerActivity /></MemoryRouter>);
  await waitFor(() => expect(chip().textContent).toBe("ControlOff"));
});

it("is a section of its own", () => {
  expect(sectionFor("/desktop")?.label).toBe("Desktop Control");
});

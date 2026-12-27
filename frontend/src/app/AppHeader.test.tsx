import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import fixture from "../fixtures/overview.json";
import { LiveProvider } from "../lib/live";
import { AppHeader } from "./AppHeader";

class Quiet {
  readyState = 1;
  onopen = null;
  onerror = null;
  onmessage = null;
  addEventListener() {}
  close() {}
}

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.stubGlobal("EventSource", Quiet);
  vi.stubGlobal("fetch", vi.fn(async (url: string) => ({
    ok: true, status: 200,
    json: async () => url.includes("/api/overview") ? fixture : url.includes("/api/events") ? { types: [] } : {},
  })));
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("shows the office's own header on another page, with restart, camera and chat", async () => {
  const chat = vi.fn();
  render(<MemoryRouter initialEntries={["/tasks"]}><LiveProvider><AppHeader page="Tasks" onChat={chat} /></LiveProvider></MemoryRouter>);
  expect((await screen.findByRole("button", { name: "Open menu" })).textContent).toContain("ΛCME");
  expect(screen.getAllByTestId("topbar")).toHaveLength(1);
  expect(screen.getByRole("button", { name: /restart/i })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Message the team" }));
  expect(chat).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "Camera" }));
  expect(screen.getByRole("dialog", { name: "Live camera" })).toBeTruthy();
});

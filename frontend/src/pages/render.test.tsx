import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../app/App";
import fixture from "../fixtures/overview.json";

class Quiet {
  readyState = 1;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: (() => void) | null = null;
  addEventListener() {}
  close() {}
}

beforeEach(() => {
  vi.stubGlobal("EventSource", Quiet);
  vi.stubGlobal("fetch", vi.fn(async (url: string) => ({
    ok: true,
    json: async () =>
      url.includes("/api/overview") ? fixture : url.includes("/api/events") ? { types: ["task.created"] } : { talk: [] },
  })));
});
afterEach(() => { vi.unstubAllGlobals(); cleanup(); });

import { cleanup } from "@testing-library/react";

it("opens on the office with the Command Center's cards under it, and /office leads there", async () => {
  render(<MemoryRouter initialEntries={["/office"]}><App /></MemoryRouter>);
  await waitFor(() => expect(screen.getByTestId("hologram")).toBeTruthy());
  expect(screen.getByText("Pending Approval")).toBeTruthy();
  expect(screen.getAllByTestId("office")).toHaveLength(1);
  expect(screen.queryByText(/Good (morning|afternoon|evening)/i)).toBeNull(); // the room greets already
  expect(screen.getAllByText(fixture.name.toUpperCase()).length).toBeGreaterThan(0);
});

import { Boundary } from "../app/Boundary";

it("shows an error card when a page throws", () => {
  const Bad = () => {
    throw new Error("boom");
  };
  vi.spyOn(console, "error").mockImplementation(() => {});
  render(<Boundary><Bad /></Boundary>);
  expect(screen.getByRole("alert").textContent).toContain("boom");
});

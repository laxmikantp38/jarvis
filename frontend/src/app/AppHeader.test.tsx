import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import fixture from "../fixtures/overview.json";
import { LiveProvider } from "../lib/live";
import { Shell } from "./Shell";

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

const open = (path: string) => render(<MemoryRouter initialEntries={[path]}><LiveProvider><Shell><p>page</p></Shell></LiveProvider></MemoryRouter>);

it.each(["/", "/tasks", "/office"])("has one header with every page as an icon and one footer with the controls on %s", async (path) => {
  open(path);
  expect((await screen.findByRole("link", { name: /: home$/ })).textContent).toContain("ACME");
  expect(screen.getAllByTestId("topbar")).toHaveLength(1);
  const pages = within(screen.getByRole("navigation", { name: "Sections" }));
  for (const name of ["Command Center", "Workspace Overview", "Task Manager", "Chiku Jobs", "Alarms & Scheduler", "Settings"]) expect(pages.getByRole("link", { name })).toBeTruthy();
  expect(pages.queryByRole("link", { name: "Virtual Office" })).toBeNull(); // on Windows the office is Home
  expect(screen.queryByRole("button", { name: "Open menu" })).toBeNull(); // no sidebar
  const bar = within(within(screen.getByTestId("footer")).getByRole("group", { name: "Office controls" }));
  for (const name of [/the voice$/, "Camera", "Desktop control", /the team$/, "More controls", "Shut down"]) expect(bar.getAllByRole("button", { name }).length).toBeGreaterThan(0);
  expect(screen.getByRole("button", { name: /^Restart/ })).toBeTruthy();
});

it("opens the message bar and the camera from the footer", async () => {
  open("/tasks");
  await screen.findByRole("link", { name: /: home$/ });
  expect(screen.queryByRole("textbox", { name: "Command" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Message the team" }));
  expect(screen.getByRole("textbox", { name: "Command" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Camera" }));
  expect(screen.getByRole("dialog", { name: "Live camera" })).toBeTruthy();
});

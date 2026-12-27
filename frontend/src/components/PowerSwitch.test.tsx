import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { PowerSwitch } from "./PowerSwitch";
import type { PowerBody } from "./PowerSwitch";

let answer: PowerBody | null = null;
const reload = vi.fn();
vi.mock("../lib/live", () => ({ useLive: () => ({ overview: { name: "Marvis", paused: false, online: true }, connected: true, error: "", checks: [] }) }));
vi.mock("../lib/resource", () => ({ useResource: () => ({ data: answer, error: "", loading: false, updatedAt: 1, reload }) }));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("shows On, Pausing with the running count, and Off", () => {
  answer = { state: "on", since: null, running: 0 };
  const { rerender } = render(<PowerSwitch />);
  expect(screen.getByTestId("power-switch").textContent).toBe("SystemOn");

  answer = { state: "pausing", since: "2026-12-05T10:00:00Z", running: 2 };
  rerender(<PowerSwitch />);
  expect(screen.getByTestId("power-switch").textContent).toBe("SystemPausing 2");
  expect(screen.getByTestId("power-switch").dataset.state).toBe("pausing");

  answer = { state: "off", since: "2026-12-05T10:00:00Z", running: 0 };
  rerender(<PowerSwitch />);
  expect(screen.getByTestId("power-switch").textContent).toBe("SystemOff");
});

it("asks before turning off and posts the new state", async () => {
  answer = { state: "on", since: null, running: 0 };
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
  const fetched = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ ok: true, message: "Paused." }), { status: 200 }));
  render(<PowerSwitch />);
  fireEvent.click(screen.getByTestId("power-switch"));
  fireEvent.click(screen.getByRole("menuitem", { name: /Pause all work/ }));
  expect(confirm).toHaveBeenCalled();
  await waitFor(() => expect(fetched).toHaveBeenCalled());
  const [url, init] = fetched.mock.calls[0];
  expect(url).toBe("/api/system/power");
  expect(JSON.parse(String((init as RequestInit).body))).toEqual({ state: "off" });
  await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Paused."));
});

it("turns on without a confirm when off", async () => {
  answer = { state: "off", since: "2026-12-05T10:00:00Z", running: 0 };
  const confirm = vi.spyOn(window, "confirm");
  const fetched = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ ok: true, message: "Resumed." }), { status: 200 }));
  render(<PowerSwitch />);
  fireEvent.click(screen.getByTestId("power-switch"));
  fireEvent.click(screen.getByRole("menuitem", { name: "Turn on" }));
  expect(confirm).not.toHaveBeenCalled();
  await waitFor(() => expect(fetched).toHaveBeenCalled());
  expect(JSON.parse(String((fetched.mock.calls[0][1] as RequestInit).body))).toEqual({ state: "on" });
});

it("shuts down completely after a yes, and does nothing after a no", async () => {
  answer = { state: "on", since: null, running: 0 };
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  vi.spyOn(window, "close").mockImplementation(() => undefined);
  const fetched = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ ok: true, message: "Shutting down." }), { status: 200 }));
  render(<PowerSwitch />);
  fireEvent.click(screen.getByTestId("power-switch"));
  fireEvent.click(screen.getByTestId("system-shutdown"));
  expect(confirm).toHaveBeenCalled();
  expect(fetched).not.toHaveBeenCalled();

  confirm.mockReturnValue(true);
  fireEvent.click(screen.getByTestId("power-switch"));
  fireEvent.click(screen.getByTestId("system-shutdown"));
  await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Marvis is shutting down."));
  expect(fetched.mock.calls[0][0]).toBe("/api/system/quit");
  expect(JSON.parse(String((fetched.mock.calls[0][1] as RequestInit).body))).toEqual({ confirm: true, source: "app" });
});

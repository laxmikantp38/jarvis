import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { OwnerMenu } from "./OwnerMenu";
import { quitConfirm } from "./shutdown";

vi.mock("../lib/live", () => ({ useLive: () => ({ overview: { owner: "Laxmi", name: "Marvis" } }) }));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  delete (window as unknown as { pywebview?: unknown }).pywebview;
});

it("asks before quitting, posts the confirmed quit and closes the desktop window", async () => {
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
  const fetched = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ ok: true, message: "Marvis is shutting down." }), { status: 200 }));
  const quit = vi.fn().mockResolvedValue(undefined);
  (window as unknown as { pywebview: unknown }).pywebview = { api: { quit } };
  render(<OwnerMenu />);
  fireEvent.click(screen.getByTestId("owner-menu"));
  fireEvent.click(screen.getByRole("menuitem", { name: "Shut down Marvis" }));
  expect(confirm).toHaveBeenCalledWith(quitConfirm("Marvis"));
  expect(quitConfirm("Marvis")).toBe("Stop Marvis completely? Voice, team work, Telegram and reminders stop until you open Marvis again.");
  await waitFor(() => expect(quit).toHaveBeenCalled());
  const [url, init] = fetched.mock.calls[0];
  expect(url).toBe("/api/system/quit");
  expect(JSON.parse(String((init as RequestInit).body))).toEqual({ confirm: true, source: "app" });
  expect(screen.getByRole("alert").textContent).toContain("Marvis is shutting down.");
});

it("does nothing when the owner cancels", () => {
  vi.spyOn(window, "confirm").mockReturnValue(false);
  const fetched = vi.spyOn(globalThis, "fetch");
  render(<OwnerMenu />);
  fireEvent.click(screen.getByTestId("owner-menu"));
  fireEvent.click(screen.getByRole("menuitem", { name: "Shut down Marvis" }));
  expect(fetched).not.toHaveBeenCalled();
});

it("keeps Shut down only inside the menu, as its last item", () => {
  render(<OwnerMenu />);
  expect(screen.queryByTestId("shutdown-button")).toBeNull();
  fireEvent.click(screen.getByTestId("owner-menu"));
  const items = screen.getAllByRole("menuitem");
  expect(items[items.length - 1]).toBe(screen.getByTestId("shutdown-button"));
});

it("restarts after a yes: posts it and closes the window, which opens again by itself", async () => {
  vi.spyOn(window, "confirm").mockReturnValue(true);
  const fetched = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ ok: true, message: "" }), { status: 200 }));
  const quit = vi.fn().mockResolvedValue(undefined);
  (window as unknown as { pywebview: unknown }).pywebview = { api: { quit } };
  render(<OwnerMenu />);
  fireEvent.click(screen.getByTestId("owner-menu"));
  fireEvent.click(screen.getByRole("menuitem", { name: "Restart Marvis" }));
  await waitFor(() => expect(quit).toHaveBeenCalled());
  expect(fetched.mock.calls[0][0]).toBe("/api/system/restart");
  expect(screen.getByRole("alert").textContent).toContain("Marvis is restarting");
});

it("stays open and says why when a restart could not begin", async () => {
  vi.spyOn(window, "confirm").mockReturnValue(true);
  vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ detail: "The restart could not begin; nothing was stopped." }), { status: 503 }));
  render(<OwnerMenu />);
  fireEvent.click(screen.getByTestId("owner-menu"));
  fireEvent.click(screen.getByRole("menuitem", { name: "Restart Marvis" }));
  expect((await screen.findByRole("status")).textContent).toContain("nothing was stopped");
  expect(screen.queryByRole("alert")).toBeNull();
});

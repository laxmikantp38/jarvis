import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Voice } from "./Voice";

vi.mock("../../lib/zone", () => ({ useZone: () => "Asia/Kolkata" }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows why the wake word is off and saves a microphone pick", async () => {
  const sent: unknown[] = [];
  const setup = {
    enabled: true, devices: ["Desk mic"], input_device: "", engine: "local", wake: "off",
    problem: "model not installed", names: [], last_wake: null, mic: { state: "ok", device: "", problem: "" },
  };
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) => {
    if (init?.method === "POST") sent.push(JSON.parse(String(init.body)));
    return new Response(JSON.stringify(setup), { status: 200 });
  }));
  render(<Voice />);
  expect(await screen.findByText(/model not installed/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Input device"), { target: { value: "Desk mic" } });
  await waitFor(() => expect(sent).toEqual([{ input_device: "Desk mic" }]));
});

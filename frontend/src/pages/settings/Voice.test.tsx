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

it("saves interruption and follow-up picks", async () => {
  const sent: unknown[] = [];
  const setup = {
    enabled: true, devices: [], input_device: "", engine: "local", wake: "ready", names: [],
    talk: { barge_in: "auto", follow_up_s: 15, wake_sound: true, follow_up_sound: true, quiet_hours: "" },
  };
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) => {
    if (init?.method === "POST") sent.push(JSON.parse(String(init.body)));
    return new Response(JSON.stringify(setup), { status: 200 });
  }));
  render(<Voice />);
  fireEvent.change(await screen.findByLabelText("Interruption"), { target: { value: "off" } });
  fireEvent.change(screen.getByLabelText("Follow-up time"), { target: { value: "20" } });
  fireEvent.blur(screen.getByLabelText("Follow-up time"));
  await waitFor(() => expect(sent).toEqual([{ talk: { barge_in: false } }, { talk: { follow_up_s: 20 } }]));
});

it("deletes the voice samples of a wake word once confirmed", async () => {
  const sent: string[] = [];
  const setup = { enabled: true, devices: [], input_device: "", engine: "local", wake: "ready", names: [], learned: ["nova"] };
  vi.stubGlobal("confirm", vi.fn(() => true));
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") sent.push(`${url} ${String(init.body)}`);
    return new Response(JSON.stringify(setup), { status: 200 });
  }));
  render(<Voice />);
  fireEvent.click(await screen.findByText("Delete voice samples"));
  await waitFor(() => expect(sent).toEqual(['/api/voice/setup/forget {"name":"nova"}']));
});

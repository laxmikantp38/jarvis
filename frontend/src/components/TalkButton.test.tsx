import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { TalkButton } from "./TalkButton";
import { onVoiceEvent, resetVoiceLive } from "../lib/useHandsFree";

vi.mock("../lib/live", () => ({ useLive: () => ({ overview: { name: "Chief Name" }, connected: true }) }));

const LISTENING = { state: "listening", phase: "idle", muted: false, member: "", mic_ok: true, enabled: true, level: 0, text: "" };

let posts: [string, unknown][];
let reply: { ok: boolean; status: number; body: Record<string, unknown> };
const onError = vi.fn();

beforeEach(() => {
  resetVoiceLive();
  posts = [];
  onError.mockReset();
  reply = { ok: true, status: 200, body: { ...LISTENING, state: "wake", phase: "activated", ok: true, message: "" } };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method !== "POST") return { ok: true, status: 200, json: async () => LISTENING };
      posts.push([url, JSON.parse(String(init.body))]);
      return { ok: reply.ok, status: reply.status, json: async () => reply.body };
    }),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const button = () => screen.getByRole("button") as HTMLButtonElement;

it("starts a talk with the open member through the service, never a page microphone", async () => {
  const getUserMedia = vi.fn();
  vi.stubGlobal("navigator", { ...navigator, mediaDevices: { getUserMedia } });
  render(<TalkButton member="producer" onError={onError} />);
  await waitFor(() => expect(button().dataset.state).toBe("ready"));
  expect(button().textContent).toBe("Talk");
  await act(async () => fireEvent.click(button()));
  expect(posts).toEqual([["/api/voice/live/talk", { member: "producer" }]]);
  expect(button().dataset.state).toBe("talking");
  expect(button().textContent).toBe("Awake");
  expect(getUserMedia).not.toHaveBeenCalled();
});

it("follows the talk, then is ready again", async () => {
  render(<TalkButton member="" onError={onError} />);
  await waitFor(() => expect(button().dataset.state).toBe("ready"));
  for (const [state, phase, said] of [["listening", "listening", "Listening"], ["thinking", "processing", "Thinking"], ["speaking", "responding", "Speaking"]]) {
    act(() => onVoiceEvent({ ...LISTENING, state, phase, member: "Zoya" }));
    expect(button().textContent).toBe(said);
    expect(button().disabled).toBe(true);
  }
  act(() => onVoiceEvent(LISTENING));
  expect(button().dataset.state).toBe("ready");
});

it("is off with the reason while muted, resting, off or without sound", async () => {
  render(<TalkButton member="" onError={onError} />);
  await waitFor(() => expect(button().dataset.state).toBe("ready"));
  for (const [change, why] of [[{ state: "muted", muted: true }, "muted"], [{ state: "dnd" }, "Do not disturb"], [{ state: "off" }, "off"], [{ mic_ok: false }, "No sound"]] as const) {
    act(() => onVoiceEvent({ ...LISTENING, ...change }));
    expect(button().disabled).toBe(true);
    expect(button().title).toContain(why);
  }
});

it("says why the service refused", async () => {
  reply = { ok: false, status: 409, body: { ...LISTENING, ok: false, message: "A talk is already open." } };
  render(<TalkButton member="" onError={onError} />);
  await waitFor(() => expect(button().dataset.state).toBe("ready"));
  await act(async () => fireEvent.click(button()));
  expect(onError).toHaveBeenLastCalledWith("A talk is already open.");
  expect(button().dataset.state).toBe("ready");
});

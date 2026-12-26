import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { HandsFree } from "./HandsFree";
import { ScreenGlow, glowOf } from "./ScreenGlow";
import { CoreFx, coreColour, coreLevel, coreTint } from "./fx/CoreFx";
import type { CoreShape } from "./fx/CoreFx";
import { UNKNOWN, onVoiceEvent, resetVoiceLive } from "../lib/useHandsFree";
import type { VoiceLive } from "../lib/useHandsFree";
import { reloadAnimations, setAnimations } from "../lib/motion";

vi.mock("../lib/live", () => ({ useLive: () => ({ overview: { name: "Chief Name" }, connected: true }) }));

const LISTENING = { state: "listening", muted: false, member: "", mic_ok: true, enabled: true, level: 0, text: "Listening for 'Chief Name'" };
const MUTED = { ...LISTENING, state: "muted", muted: true, mic_ok: false, text: "Muted" };

let posts: unknown[];
let served: Record<string, unknown>;

beforeEach(() => {
  resetVoiceLive();
  posts = [];
  served = LISTENING;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as { muted: boolean };
        posts.push(body);
        served = body.muted ? MUTED : LISTENING;
      }
      return { ok: true, status: 200, json: async () => served };
    }),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows the service voice listening by default, with its status line, and never opens a browser mic", async () => {
  render(<HandsFree />);
  const button = screen.getByTestId("hands-free");
  await waitFor(() => expect(button.getAttribute("data-status")).toBe("listening"));
  expect(button.getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByTestId("voice-status").textContent).toBe("Listening for 'Chief Name'");
  expect((window as unknown as Record<string, unknown>).webkitSpeechRecognition).toBeUndefined();
});

it("a click mutes through the service and turns the icon pink-red; another click unmutes", async () => {
  render(<HandsFree />);
  const button = screen.getByTestId("hands-free");
  await waitFor(() => expect(button.getAttribute("data-status")).toBe("listening"));
  await act(async () => fireEvent.click(button));
  await waitFor(() => expect(button.getAttribute("data-status")).toBe("muted"));
  expect(posts).toEqual([{ muted: true }]);
  expect(button.style.color).toBe("rgb(255, 51, 102)");
  expect(screen.getByTestId("voice-status").textContent).toBe("Muted");
  await act(async () => fireEvent.click(button));
  await waitFor(() => expect(button.getAttribute("data-status")).toBe("listening"));
  expect(posts).toEqual([{ muted: true }, { muted: false }]);
});

it("do not disturb shows amber with the resume line, and a click ends it instead of muting", async () => {
  served = { ...LISTENING, state: "dnd", text: "Do not disturb — say 'Chief Name, I'm back'" };
  render(<HandsFree />);
  const button = screen.getByTestId("hands-free");
  await waitFor(() => expect(button.getAttribute("data-status")).toBe("dnd"));
  expect(button.style.color).toBe("rgb(255, 149, 0)");
  expect(button.getAttribute("aria-pressed")).toBe("false");
  expect(screen.getByTestId("voice-status").textContent).toBe("Do not disturb — say 'Chief Name, I'm back'");
  expect(glowOf({ ...UNKNOWN, state: "dnd", enabled: true }).colour).toBe("#ff9500");
  await act(async () => fireEvent.click(button));
  await waitFor(() => expect(button.getAttribute("data-status")).toBe("listening"));
  expect(posts).toEqual([{ muted: false }]);
});

it("follows live voice.state events", async () => {
  render(<HandsFree />);
  await waitFor(() => expect(screen.getByTestId("hands-free").getAttribute("data-status")).toBe("listening"));
  act(() => onVoiceEvent({ ...LISTENING, state: "speaking", member: "Zoya", text: "Zoya is speaking", level: 0.5 }));
  expect(screen.getByTestId("hands-free").getAttribute("data-status")).toBe("speaking");
  expect(screen.getByTestId("voice-status").textContent).toBe("Zoya is speaking");
});

it("says why when there is no microphone", async () => {
  served = { ...LISTENING, state: "error", mic_ok: false, text: "no microphone found" };
  render(<HandsFree />);
  await waitFor(() => expect(screen.getByTestId("voice-status").textContent).toBe("no microphone found"));
  expect(screen.getByTestId("hands-free").getAttribute("aria-pressed")).toBe("false");
});

const voice = (patch: Partial<VoiceLive>): VoiceLive => ({ ...UNKNOWN, enabled: true, ...patch });

it("gives the screen glow the spec's colour for each state", () => {
  expect(glowOf(voice({ state: "muted" })).colour).toBe("#ff3366");
  expect(glowOf(voice({ state: "listening" })).colour).toBe("#00d4ff");
  expect(glowOf(voice({ state: "wake" }))).toMatchObject({ colour: "#ffb547", flash: true });
  expect(glowOf(voice({ state: "thinking" })).colour).toBe("#ff6b00");
  expect(glowOf(voice({ state: "speaking" })).colour).toBe("#20d98a");
  expect(glowOf(voice({ state: "error" })).colour).toBe("#ff3355");
  expect(glowOf(voice({ state: "listening" })).strength).toBeLessThan(glowOf(voice({ state: "muted" })).strength);
  const quiet = glowOf(voice({ state: "speaking", level: 0 })).strength;
  expect(glowOf(voice({ state: "speaking", level: 1 })).strength).toBeGreaterThan(quiet); // pulses with the voice
});

it("draws the glow around the window only once the service has said the state", async () => {
  served = MUTED;
  render(<ScreenGlow />);
  await waitFor(() => expect(screen.getByTestId("screen-glow").getAttribute("data-state")).toBe("muted"));
  expect(screen.getByTestId("screen-glow").style.boxShadow).toContain("inset");
});

it("tints the office centrepiece green with the voice speaking, orange thinking, pink-red muted", () => {
  expect(coreColour("speaking")).toBe("#20d98a");
  expect(coreLevel("speaking", 0.8)).toBe("0.800");
  expect(coreTint("speaking")).toContain("var(--voice-level");
  expect(coreColour("thinking")).toBe("#ff6b00");
  expect(coreColour("muted")).toBe("#ff3366");
  expect(coreLevel("muted", 0.8)).toBe("0");
  expect(coreTint("muted")).toContain("hue-rotate");
  expect(coreTint("listening")).toBe("none");
  expect(coreColour("listening")).toBe("#00d4ff");
});

it("sets the centrepiece's voice variables from the store, as colour only when animations are off", () => {
  setAnimations(false); // the canvas layer needs the live overview; the colour must show without motion anyway
  const shape = { vw: 100, vh: 100, glow: { cx: 50, cy: 50, r: 20 } } as CoreShape;
  act(() => onVoiceEvent({ ...LISTENING, state: "speaking", level: 0.8 }));
  const { container } = render(<CoreFx shape={shape} />);
  const vars = container.querySelector<HTMLElement>('[data-fx="core-voice"]')!;
  expect(vars.style.getPropertyValue("--voice-colour")).toBe("#20d98a");
  expect(container.querySelector('[data-fx="core-tint"]')!.getAttribute("data-voice")).toBe("speaking");
  act(() => onVoiceEvent(MUTED));
  expect(vars.style.getPropertyValue("--voice-colour")).toBe("#ff3366");
  cleanup();
  localStorage.clear();
  reloadAnimations();
});

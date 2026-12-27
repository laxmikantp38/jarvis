import { act, cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { QUIET_MS, isResting, useRest } from "./rest";
import { onVoiceEvent, resetVoiceLive } from "./useHandsFree";

const LISTENING = { state: "listening", muted: false, mic_ok: true, enabled: true, phase: "idle" };
function Page() {
  useRest();
  return null;
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(document, "hasFocus").mockReturnValue(true);
  act(() => onVoiceEvent(LISTENING));
});
afterEach(() => {
  cleanup();
  resetVoiceLive();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

it("rests after a quiet minute and wakes on the mouse", () => {
  render(<Page />);
  expect(isResting()).toBe(false);
  act(() => void vi.advanceTimersByTime(QUIET_MS + 100));
  expect(isResting()).toBe(true);
  expect(document.documentElement.dataset.rest).toBe("on");
  act(() => void window.dispatchEvent(new Event("pointermove")));
  expect(isResting()).toBe(false);
});

it("rests at once behind another window, but never while the voice is awake", () => {
  render(<Page />);
  act(() => void window.dispatchEvent(new Event("blur")));
  expect(isResting()).toBe(true);
  act(() => onVoiceEvent({ ...LISTENING, state: "speaking" }));
  expect(isResting()).toBe(false);
  act(() => onVoiceEvent(LISTENING));
  expect(isResting()).toBe(true);
  act(() => void window.dispatchEvent(new Event("focus")));
  expect(isResting()).toBe(false);
});

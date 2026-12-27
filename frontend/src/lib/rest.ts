/**
 * When the page's motion may rest: nobody is looking at it, or nothing has happened for a while. Resting
 * freezes the ambient animations on their current picture (canvases stop redrawing, looping CSS pauses);
 * nothing disappears. The mouse, a key, the window coming to the front, or the voice wakes it at once.
 */
import { useEffect } from "react";
import { useVoiceLive } from "./useHandsFree";
import { useVoicePhase } from "./voiceState";

export const QUIET_MS = 20_000;

let resting = false;
let front = true;
let voice = false;
let touchedAt = 0;
let timer: ReturnType<typeof setTimeout> | undefined;
const listeners = new Set<() => void>();

export const isResting = (): boolean => resting;

export function onRest(fn: () => void): () => void {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

function settle(): void {
  clearTimeout(timer);
  const left = touchedAt + QUIET_MS - Date.now();
  const next = !voice && (!front || left <= 0);
  if (!next && !voice) timer = setTimeout(settle, Math.max(50, left));
  if (next === resting) return;
  resting = next;
  document.documentElement.dataset.rest = resting ? "on" : "off";
  listeners.forEach((fn) => fn());
}

/** Something happened that he may be watching. */
function touch(): void {
  const now = Date.now();
  if (!resting && now - touchedAt < 1000) return; // a moving mouse: once a second is enough
  touchedAt = now;
  settle();
}

/** The voice is awake (heard its name, thinking, speaking) or push-to-talk is on: motion never rests then. */
export function setVoiceAwake(on: boolean): void {
  if (voice === on) return;
  voice = on;
  touchedAt = Date.now();
  settle();
}

const TOUCHES = ["pointermove", "pointerdown", "keydown", "wheel"] as const;

/** Mounted once, by the shell. */
export function useRest(): void {
  const live = useVoiceLive();
  const phase = useVoicePhase();
  const awake = phase !== "idle" || ["wake", "thinking", "speaking"].includes(live.state) || Boolean(live.member);
  useEffect(() => setVoiceAwake(awake), [awake]);
  useEffect(() => {
    const focus = () => {
      front = true;
      touchedAt = Date.now();
      settle();
    };
    const blur = () => {
      front = false;
      settle();
    };
    front = document.hasFocus();
    touchedAt = Date.now();
    settle();
    TOUCHES.forEach((t) => window.addEventListener(t, touch, { passive: true }));
    window.addEventListener("focus", focus);
    window.addEventListener("blur", blur);
    return () => {
      clearTimeout(timer);
      TOUCHES.forEach((t) => window.removeEventListener(t, touch));
      window.removeEventListener("focus", focus);
      window.removeEventListener("blur", blur);
      resting = false;
      delete document.documentElement.dataset.rest;
      listeners.forEach((fn) => fn());
    };
  }, []);
}

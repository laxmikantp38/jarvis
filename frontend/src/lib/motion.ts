/**
 * Motion switch and the page's one frame loop.
 *
 * Every animation layer is additive: it renders only while `motionOn()` is true, which is the owner's
 * "Animations" choice (kept per browser, on by default) and not `prefers-reduced-motion: reduce`.
 * With motion off nothing extra is mounted, so the pages are exactly the flat design.
 */
import { useSyncExternalStore } from "react";

const KEY = "assistant.animations";

function readPref(): boolean {
  try {
    return window.localStorage.getItem(KEY) !== "0";
  } catch {
    return true;
  }
}

const query: MediaQueryList | null =
  typeof window !== "undefined" && typeof window.matchMedia === "function" ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;

let pref = typeof window === "undefined" ? true : readPref();
const listeners = new Set<() => void>();

function reduced(): boolean {
  return Boolean(query?.matches);
}

/** True when the animation layers may run. */
export function motionOn(): boolean {
  return pref && !reduced();
}

function publish() {
  if (typeof document !== "undefined") document.documentElement.dataset.motion = motionOn() ? "on" : "off";
  listeners.forEach((l) => l());
}

/** The owner's own choice ("Animations" in the command bar's menu). */
export function setAnimations(on: boolean): void {
  pref = on;
  try {
    window.localStorage.setItem(KEY, on ? "1" : "0");
  } catch {
    /* private mode: the choice lasts for this visit only */
  }
  publish();
}

export function animationsPref(): boolean {
  return pref;
}

/** Re-read the stored choice (used by tests, and when another tab changed it). */
export function reloadAnimations(): void {
  pref = readPref();
  publish();
}

function subscribe(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

if (query && typeof query.addEventListener === "function") query.addEventListener("change", publish);
if (typeof document !== "undefined") document.documentElement.dataset.motion = motionOn() ? "on" : "off";

/** Whether the animation layers should render right now. */
export function useMotion(): boolean {
  return useSyncExternalStore(subscribe, motionOn, () => true);
}

/** The owner's own switch, for the menu's checkbox. */
export function useAnimationsPref(): { on: boolean; reducedBySystem: boolean } {
  const on = useSyncExternalStore(subscribe, animationsPref, () => true);
  const reducedBySystem = useSyncExternalStore(subscribe, reduced, () => false);
  return { on, reducedBySystem };
}

/* ---- one requestAnimationFrame loop, shared by every canvas and meter on the page ---- */

export type Tick = (now: number, dt: number) => void;
const ticks = new Set<Tick>();
let raf = 0;
let last = 0;

function frame(now: number) {
  raf = 0;
  if (ticks.size === 0 || (typeof document !== "undefined" && document.hidden)) return;
  const dt = last ? Math.min(100, now - last) : 16;
  last = now;
  for (const t of Array.from(ticks)) {
    try {
      t(now, dt);
    } catch (failure) {
      ticks.delete(t); // one broken effect must not stop everything else that moves
      console.error("an animation stopped", failure);
    }
  }
  raf = requestAnimationFrame(frame);
}

function start() {
  if (raf || ticks.size === 0 || typeof requestAnimationFrame !== "function") return;
  last = 0;
  raf = requestAnimationFrame(frame);
}

/** Run `tick` every frame until the returned function is called. The loop sleeps while the tab is hidden. */
export function onFrame(tick: Tick): () => void {
  ticks.add(tick);
  start();
  return () => {
    ticks.delete(tick);
    if (ticks.size === 0 && raf) {
      cancelAnimationFrame(raf);
      raf = 0;
    }
  };
}

if (typeof document !== "undefined") document.addEventListener("visibilitychange", () => !document.hidden && start());

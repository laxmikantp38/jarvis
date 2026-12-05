/**
 * A frame-rate governor for the animation layers. It looks at the real frame rate over roughly one-second
 * windows; when it is under the target the particle budget is scaled down until the rate is stable again.
 * It only ever lowers the budget (a slow recovery would make the load, and so the picture, pulse).
 */
export const TARGET_FPS = 50;
const WINDOW_MS = 1000;
const FLOOR = 0.25;

let quality = 1;
let windowStart = 0;
let frames = 0;
let lastNow = 0;
let broken = false;

/** The share of the full particle budget to draw, 0.25 to 1. */
export function qualityNow(): number {
  return quality;
}

/** Feed one frame's timestamp. Safe to call once per frame from any number of canvases (a repeat is ignored). */
export function governFrame(now: number): void {
  if (now === lastNow) return;
  // A gap this long means the tab was hidden or the page stalled for another reason: not a measurement.
  if (lastNow && now - lastNow > 500) broken = true;
  lastNow = now;
  if (!windowStart) windowStart = now;
  frames += 1;
  if (now - windowStart < WINDOW_MS) return;
  const fps = (frames * 1000) / (now - windowStart);
  if (!broken && fps < TARGET_FPS) quality = Math.max(FLOOR, quality * 0.8);
  windowStart = now;
  frames = 0;
  broken = false;
}

/** For tests. */
export function resetQuality(): void {
  quality = 1;
  windowStart = 0;
  frames = 0;
  lastNow = 0;
  broken = false;
}

import { useEffect } from "react";
import type { RefObject } from "react";
import { isResting, onRest } from "../../lib/rest";

/** The most the stage turns towards the pointer, in degrees (sideways, and up and down). */
export const MAX_TURN = 3.5;
export const MAX_TILT = 2.5;
/** After this long without the pointer moving, the stage drifts slowly on its own. */
const IDLE_MS = 6000;
/** The loop writes at most this often (about 30 frames a second is plenty for a gentle tilt). */
const FRAME_MS = 33;

/** Where the stage should point: towards the pointer while it moves, a slow drift otherwise. */
export function tiltTarget(pointer: { x: number; y: number } | null, now: number): { rx: number; ry: number } {
  if (pointer) return { rx: -(pointer.y - 0.5) * 2 * MAX_TILT, ry: (pointer.x - 0.5) * 2 * MAX_TURN };
  const t = now / 1000;
  return { rx: Math.sin(t * 0.07 + 1) * MAX_TILT * 0.35, ry: Math.sin(t * 0.11) * MAX_TURN * 0.45 };
}

/**
 * Tilt the office's 2.5D stage with the mouse, drifting when idle. One requestAnimationFrame loop writes two
 * CSS variables (registered as non-inheriting, so nothing below recalculates); no React render per frame.
 * It stops while the page is hidden, and does nothing at all with animations off.
 */
export function useTilt(stage: RefObject<HTMLElement>, rig: RefObject<HTMLElement>, on: boolean): void {
  useEffect(() => {
    const area = stage.current;
    const el = rig.current;
    if (!area || !el) return;
    if (!on) {
      el.style.setProperty("--rx", "0deg");
      el.style.setProperty("--ry", "0deg");
      return;
    }
    let pointer: { x: number; y: number } | null = null;
    let movedAt = 0;
    let rx = 0;
    let ry = 0;
    let last = 0;
    let frame = 0;
    const move = (e: PointerEvent) => {
      const r = area.getBoundingClientRect();
      if (!r.width || !r.height) return;
      pointer = { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
      movedAt = performance.now();
    };
    const step = (now: number) => {
      frame = window.requestAnimationFrame(step);
      if (now - last < FRAME_MS) return;
      const dt = last ? Math.min(0.2, (now - last) / 1000) : 0;
      last = now;
      const goal = tiltTarget(pointer && now - movedAt < IDLE_MS ? pointer : null, now);
      const k = 1 - Math.exp(-dt * 3);
      rx += (goal.rx - rx) * k;
      ry += (goal.ry - ry) * k;
      el.style.setProperty("--rx", `${rx.toFixed(3)}deg`);
      el.style.setProperty("--ry", `${ry.toFixed(3)}deg`);
    };
    const start = () => {
      if (!frame && !document.hidden && !isResting()) {
        last = 0;
        frame = window.requestAnimationFrame(step);
      }
    };
    const stop = () => {
      window.cancelAnimationFrame(frame);
      frame = 0;
    };
    const leave = () => {
      pointer = null;
    };
    const visibility = () => (document.hidden || isResting() ? stop() : start());
    area.addEventListener("pointermove", move);
    area.addEventListener("pointerleave", leave);
    document.addEventListener("visibilitychange", visibility);
    const unrest = onRest(visibility);
    start();
    return () => {
      unrest();
      stop();
      area.removeEventListener("pointermove", move);
      area.removeEventListener("pointerleave", leave);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [stage, rig, on]);
}

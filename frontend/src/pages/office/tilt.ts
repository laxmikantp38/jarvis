import { useEffect } from "react";
import type { RefObject } from "react";
import { onFrame } from "../../lib/motion";
import { beatOf } from "../../lib/pace";
import { isResting, onRest } from "../../lib/rest";

/** The most the room turns towards the pointer, in degrees (sideways, and up and down). */
export const MAX_TURN = 2.2;
export const MAX_TILT = 1.4;
/** After this long without the pointer moving, the room drifts slowly on its own. */
const IDLE_MS = 6000;

/** Where the room should point: towards the pointer while it moves, a slow drift otherwise. */
export function tiltTarget(pointer: { x: number; y: number } | null, now: number): { rx: number; ry: number } {
  if (pointer) return { rx: -(pointer.y - 0.5) * 2 * MAX_TILT, ry: (pointer.x - 0.5) * 2 * MAX_TURN };
  const t = now / 1000;
  return { rx: Math.sin(t * 0.17 + 1) * MAX_TILT * 0.35, ry: Math.sin(t * 0.23) * MAX_TURN * 0.5 };
}

/**
 * The room leans with the mouse, and drifts when it is still. It moves on the page's shared beat and writes two
 * CSS variables that nothing inherits, so no part of the page is laid out again. It stands still while the page rests.
 */
export function useTilt(area: RefObject<HTMLElement>, room: RefObject<HTMLElement>, on: boolean): void {
  useEffect(() => {
    const box = area.current;
    if (!box || !on) return;
    let pointer: { x: number; y: number } | null = null;
    let [movedAt, last, rx, ry] = [0, 0, 0, 0];
    const move = (e: PointerEvent) => {
      const r = box.getBoundingClientRect();
      if (!r.width || !r.height) return;
      pointer = { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
      movedAt = performance.now();
    };
    const leave = () => { pointer = null; };
    const step = (now: number) => {
      if (beatOf(now) === beatOf(last)) return;
      const dt = last ? Math.min(0.2, (now - last) / 1000) : 0;
      last = now;
      const goal = tiltTarget(pointer && now - movedAt < IDLE_MS ? pointer : null, now);
      const k = 1 - Math.exp(-dt * 3);
      rx += (goal.rx - rx) * k;
      ry += (goal.ry - ry) * k;
      room.current?.style.setProperty("--rx", `${rx.toFixed(3)}deg`);
      room.current?.style.setProperty("--ry", `${ry.toFixed(3)}deg`);
    };
    let off: (() => void) | undefined;
    const run = () => {
      if (isResting()) {
        off?.();
        off = undefined;
      } else {
        last = 0;
        off ??= onFrame(step);
      }
    };
    run();
    const unrest = onRest(run);
    box.addEventListener("pointermove", move);
    box.addEventListener("pointerleave", leave);
    return () => {
      unrest();
      off?.();
      box.removeEventListener("pointermove", move);
      box.removeEventListener("pointerleave", leave);
    };
  }, [area, room, on]);
}

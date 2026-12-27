import { useEffect, useRef } from "react";
import type { RefObject } from "react";
import { onFrame } from "../../lib/motion";
import { beatOf } from "../../lib/pace";
import { isResting, onRest } from "../../lib/rest";
import { governFrame } from "./quality";

/** Device pixel ratio is capped so the canvases stay cheap on integrated graphics. */
export const MAX_DPR = 1.5;

export type Draw = (ctx: CanvasRenderingContext2D, w: number, h: number, now: number, dt: number) => void;

const SLOW_FPS = 20;

/**
 * A transparent canvas that fills its box and is redrawn from the page's one frame loop, at most `fps`
 * times a second. It keeps its last picture while the page rests (lib/rest.ts). `w` and `h` handed to `draw` are the canvas's pixel size.
 */
export function useCanvasLoop(draw: Draw, fps = 60, maxDpr = MAX_DPR): RefObject<HTMLCanvasElement> {
  const ref = useRef<HTMLCanvasElement>(null);
  const latest = useRef(draw);
  latest.current = draw;
  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d") ?? null;
    if (!canvas || !ctx) return;
    const fit = () => {
      const dpr = Math.min(maxDpr, window.devicePixelRatio || 1);
      const w = Math.max(1, Math.round(canvas.clientWidth * dpr));
      const h = Math.max(1, Math.round(canvas.clientHeight * dpr));
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w;
        canvas.height = h;
      }
    };
    fit();
    const watch = typeof ResizeObserver === "function" ? new ResizeObserver(fit) : null;
    watch?.observe(canvas);
    const gap = 1000 / fps - 2;
    // A slow canvas draws on the page's shared beat, in the same picture as everything else that moves.
    const onBeat = fps <= SLOW_FPS;
    let lastDraw = -1e9;
    const draw = (now: number, dt: number) => {
      governFrame(now);
      if (onBeat ? beatOf(now) === beatOf(lastDraw) : now - lastDraw < gap) return;
      const step = lastDraw < 0 ? 16 : Math.min(100, now - lastDraw);
      lastDraw = now;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      latest.current(ctx, canvas.width, canvas.height, now, step || dt);
    };
    let off: (() => void) | undefined;
    const run = () => {
      if (isResting()) {
        off?.();
        off = undefined;
      } else off ??= onFrame(draw);
    };
    run();
    const unrest = onRest(run);
    return () => {
      unrest();
      off?.();
      watch?.disconnect();
    };
  }, [fps, maxDpr]);
  return ref;
}

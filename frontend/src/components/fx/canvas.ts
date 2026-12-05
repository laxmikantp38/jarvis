import { useEffect, useRef } from "react";
import type { RefObject } from "react";
import { onFrame } from "../../lib/motion";
import { governFrame } from "./quality";

/** Device pixel ratio is capped so the canvases stay cheap on integrated graphics. */
export const MAX_DPR = 1.5;

export type Draw = (ctx: CanvasRenderingContext2D, w: number, h: number, now: number, dt: number) => void;

/**
 * A transparent canvas that fills its box and is redrawn from the page's one frame loop, at most `fps`
 * times a second. `w` and `h` handed to `draw` are the canvas's pixel size.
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
    let lastDraw = -1e9;
    const off = onFrame((now, dt) => {
      governFrame(now);
      if (now - lastDraw < gap) return;
      const step = lastDraw < 0 ? 16 : Math.min(100, now - lastDraw);
      lastDraw = now;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      latest.current(ctx, canvas.width, canvas.height, now, step || dt);
    });
    return () => {
      off();
      watch?.disconnect();
    };
  }, [fps, maxDpr]);
  return ref;
}

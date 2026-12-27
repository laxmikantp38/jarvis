/**
 * One clock for everything that moves for ever. A looping CSS animation makes the browser redraw the page
 * sixty times a second for as long as it runs; dozens of them, plus the canvases, took half of a small
 * computer. So the loops are paused in CSS (`data-paced`, polish.css and life.css) and moved on from here,
 * all in the same picture and in step with the canvases and the office's tilt, ten to sixteen times a second.
 * Animations that run once stay smooth. While the page rests everything stands still on its last picture.
 */
import { useEffect } from "react";
import { motionOn, onFrame, useMotion } from "./motion";
import { isResting, onRest } from "./rest";

const SMALL_COMPUTER = 4;
/** A computer with few cores draws fewer pictures. */
export const BEAT_MS = (navigator.hardwareConcurrency || 8) <= SMALL_COMPUTER ? 100 : 60;
/** The list of loops is read again this often (beats): elements come and go. */
const LOOK_EVERY = 8;

/** The beat a frame belongs to: whatever draws on a new beat only, draws in the same picture as the rest. */
export const beatOf = (now: number): number => Math.floor(now / BEAT_MS);

function loops(): Animation[] {
  return document.getAnimations().filter((a) => {
    return (a as CSSAnimation).animationName && a.playState === "paused" && a.effect?.getComputedTiming().iterations === Infinity;
  });
}

function advance(moving: Animation[], ms: number): void {
  for (const a of moving) a.currentTime = Number(a.currentTime ?? 0) + ms * a.playbackRate;
}

/** Mounted once, by the shell. */
export function usePace(): void {
  const on = useMotion();
  useEffect(() => {
    if (!on || !motionOn() || typeof document.getAnimations !== "function") return;
    let stop = () => {};
    const settle = () => {
      stop();
      let moving: Animation[] = [];
      let round = 0;
      if (!isResting()) {
        let [beat, last] = [-1, 0];
        stop = onFrame((now) => {
          if (beatOf(now) === beat) return;
          const ms = last ? Math.min(250, now - last) : BEAT_MS;
          [beat, last] = [beatOf(now), now];
          if (round++ % LOOK_EVERY === 0) moving = loops();
          advance(moving, ms);
        });
      } else stop = () => {};
    };
    document.documentElement.dataset.paced = "on";
    settle();
    const off = onRest(settle);
    return () => {
      off();
      stop();
      delete document.documentElement.dataset.paced;
    };
  }, [on]);
}

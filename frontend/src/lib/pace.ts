/**
 * One clock for everything that moves for ever. A looping CSS animation makes the browser redraw the page
 * sixty times a second for as long as it runs; dozens of them, plus the canvases, took half of a small
 * computer. So the loops are paused in CSS (`data-paced`, polish.css and life.css) and moved on from here,
 * all in the same picture and in step with the canvases and the office's tilt, twelve to sixteen times a second.
 * Animations that run once stay smooth. While the page rests only the people go on (`life-` names), slower.
 */
import { useEffect } from "react";
import { motionOn, onFrame, useMotion } from "./motion";
import { isResting, onRest } from "./rest";

/** A computer with few cores draws a few pictures less. */
export const BEAT_MS = (navigator.hardwareConcurrency || 8) <= 4 ? 80 : 60;
const REST_BEAT_MS = 90;
/** The list of loops is read again this often (beats): elements come and go. */
const LOOK_EVERY = 8;

/** The beat a frame belongs to: whatever draws on a new beat only, draws in the same picture as the rest. */
export const beatOf = (now: number): number => Math.floor(now / BEAT_MS);

function loops(only: string): Animation[] {
  return document.getAnimations().filter((a) => {
    const name = (a as CSSAnimation).animationName;
    return name?.startsWith(only) && a.playState === "paused" && a.effect?.getComputedTiming().iterations === Infinity;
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
          if (round++ % LOOK_EVERY === 0) moving = loops("");
          advance(moving, ms);
        });
      } else if (document.hasFocus()) {
        const timer = window.setInterval(() => {
          if (round++ % 60 === 0) moving = loops("life-");
          advance(moving, REST_BEAT_MS);
        }, REST_BEAT_MS);
        stop = () => window.clearInterval(timer);
      } else stop = () => {};
    };
    document.documentElement.dataset.paced = "on";
    settle();
    const off = onRest(settle);
    window.addEventListener("focus", settle);
    window.addEventListener("blur", settle);
    return () => {
      off();
      stop();
      delete document.documentElement.dataset.paced;
      window.removeEventListener("focus", settle);
      window.removeEventListener("blur", settle);
    };
  }, [on]);
}

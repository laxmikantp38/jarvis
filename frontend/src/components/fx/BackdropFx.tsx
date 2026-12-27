import { useMemo, useRef } from "react";
import { useAnyEmployeeWorking, useCoreState } from "../../lib/core";
import { useMotion } from "../../lib/motion";
import { bgRateOf, easeTo } from "../../lib/stateMap";
import { drawBgBack, drawDust, makeBg } from "./bg";
import { BACKDROP_BG } from "./bgSpecs";
import { useCanvasLoop } from "./canvas";
import { qualityNow } from "./quality";

/**
 * Motion over the Command Center's office backdrop: ceiling ring, city lights, neon pulses, floor shimmer,
 * screen glow and dust. The canvas is laid over the backdrop picture with the same cover fit, and is kept
 * faint (it sits behind the cards). Renders nothing when animations are off.
 */
export function BackdropFx() {
  return useMotion() ? <Inner /> : null;
}

function Inner() {
  const bg = useMemo(() => makeBg(BACKDROP_BG), []);
  const target = bgRateOf(useCoreState(), useAnyEmployeeWorking());
  const speed = useRef({ target, rate: target, clock: 0 });
  speed.current.target = target;
  const ref = useCanvasLoop((ctx, w, h, _now, dt) => {
    const sp = speed.current;
    sp.rate = easeTo(sp.rate, sp.target, dt); // one eased speed, applied to the scene's clock
    const dts = dt * sp.rate;
    sp.clock += dts;
    const s = Math.max(w / BACKDROP_BG.vw, h / BACKDROP_BG.vh);
    const q = qualityNow();
    ctx.save();
    ctx.translate((w - BACKDROP_BG.vw * s) / 2, (h - BACKDROP_BG.vh * s) / 2);
    ctx.scale(s, s);
    drawBgBack(ctx, bg, sp.clock, dts, q, s);
    ctx.restore();
    drawDust(ctx, bg, w, h, sp.clock, dts, q);
  }, 20, 1);
  return <canvas ref={ref} aria-hidden data-fx="backdrop" className="absolute inset-0 h-full w-full opacity-[0.35]" />;
}

import { CoreFx } from "./CoreFx";
import type { CoreShape } from "./CoreFx";

/** The Command Center hero's own geometry: the 760 x 864 crops (globe 540 high on top of the platform 324). */
const HERO: CoreShape = {
  vw: 760,
  vh: 864,
  glow: { cx: 325, cy: 240, r: 215 },
  globe: { cx: 380, cy: 270, r: 360, hole: { cx: 325, cy: 240, r: 175 } },
  rings: [
    { cx: 325, cy: 246, rx: 156, ry: 156, seconds: 24, colour: "#7fe9ff", w: 3 },
    { cx: 380, cy: 540 + 172, rx: 232, ry: 18, seconds: 18, colour: "#8cf0ff", w: 1.8 },
    { cx: 380, cy: 540 + 212, rx: 300, ry: 24, seconds: -22, colour: "#d6f6ff", w: 2.2 },
    { cx: 380, cy: 540 + 228, rx: 365, ry: 27, seconds: 30, colour: "#59d3ff", w: 2.6 },
    { cx: 380, cy: 540 + 250, rx: 372, ry: 42, seconds: -26, colour: "#ff79c8", w: 2.2 },
  ],
  core: { cx: 325, cy: 246, r: 156 },
  eyes: [{ x: 283, y: 234, r: 36 }, { x: 375, y: 234, r: 36 }],
  wave: { cx: 325, cy: 246, r: 180, amp: 9 },
  beam: { x: 380, y0: 540 + 205, y1: 330, spread: 55 },
  orbit: { cx: 325, cy: 246, r: 156 },
  arcRx: 270,
  motes: { count: 26, seed: 11 },
};

/** Animation laid over the hero art (inside its feathered mask): core rings, glow, globe drift and particles. */
export function HeroFx() {
  return <CoreFx shape={HERO} />;
}

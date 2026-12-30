import { CoreFx } from "./CoreFx";
import type { CoreShape } from "./CoreFx";

/** The globe's own geometry on its cut-out (scripts/office_designs.py). */
const GLOBE: CoreShape = {
  vw: 490,
  vh: 500,
  glow: { cx: 240, cy: 195, r: 205 },
  globe: { cx: 240, cy: 205, r: 166, hole: { cx: 242, cy: 198, r: 92 } },
  rings: [
    { cx: 240, cy: 205, rx: 170, ry: 170, seconds: 26, colour: "#7fe9ff", w: 2.6 },
    { cx: 245, cy: 402, rx: 146, ry: 11, seconds: 14, colour: "#8cf0ff", w: 2 },
    { cx: 245, cy: 434, rx: 178, ry: 15, seconds: -20, colour: "#d6f6ff", w: 2.2 },
    { cx: 245, cy: 456, rx: 196, ry: 18, seconds: 28, colour: "#59d3ff", w: 2.4 },
  ],
  core: { cx: 242, cy: 200, r: 152 },
  eyes: [{ x: 207, y: 207, r: 22 }, { x: 276, y: 207, r: 22 }],
  wave: { cx: 240, cy: 205, r: 184, amp: 7 },
  beam: { x: 245, y0: 400, y1: 210, spread: 72 },
  orbit: { cx: 240, cy: 205, r: 172 },
  arcRx: 190,
  motes: { count: 0, seed: 5 },
  dpr: 1,
};

/** The assistant itself: its turning globe with its name, coloured by its voice. `warm` is the Mac's orange. */
export function Hologram({ name, left, top, scale, platform, warm, onClick }: { name: string; left: number; top: number; scale: number; platform: boolean; warm: boolean; onClick: () => void }) {
  const low = "linear-gradient(#000 71%, transparent 80%)";
  const word = "absolute inset-x-[-60px] text-center font-display font-extrabold leading-none tracking-wide";
  const at = { top: 296, fontSize: name.length > 8 ? 46 : 58 };
  return (
    <button type="button" data-testid="hologram" aria-label={`Message ${name}`} title={`Message ${name}`} onClick={onClick}
      className="office-globe absolute origin-top-left rounded-full" style={{ left, top, width: GLOBE.vw, height: platform ? GLOBE.vh : 420, transform: `scale(${scale})` }}>
      <span className="absolute left-0 top-0 block" style={{ width: GLOBE.vw, height: GLOBE.vh, filter: warm ? "hue-rotate(188deg) saturate(1.25) brightness(1.12)" : undefined, ...(platform ? {} : { WebkitMaskImage: low, maskImage: low }) }}>
        <img alt="" draggable={false} src="/assets/studio/offices/globe.webp" className="absolute inset-0 h-full w-full" />
        <CoreFx shape={GLOBE} />
      </span>
      <span className={`${word} text-white`} style={{ ...at, textShadow: "0 0 20px var(--accent), 0 2px 8px rgba(0,0,0,0.8)" }}>{name.toUpperCase()}</span>

    </button>
  );
}

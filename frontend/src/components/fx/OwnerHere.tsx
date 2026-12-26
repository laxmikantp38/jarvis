import { LOUNGE, OWNER_SEAT, W, box } from "../../pages/office/geometry";

/**
 * Where the owner is, from /api/presence (Windows' last input). He is painted at his desk in the Owner's
 * Cabin, so while he is active at this PC only a small "at work" chip lights over him; during a short
 * break a hologram of him sits on the lounge armchair with a coffee; nothing while he is away.
 */

export type OwnerState = "desk" | "break" | "away" | "unknown";

const CHIP_W = 150;

function Chip({ at, label }: { at: [number, number]; label: string }) {
  return (
    <span
      className="absolute flex items-center justify-center gap-[0.4em] whitespace-nowrap rounded-full border border-cyan/60 bg-[#06223d]/85 font-semibold text-[#bff4ff]"
      style={{ ...box(at[0] - CHIP_W / 2, at[1], CHIP_W, 20), fontSize: `${(11 / W) * 100}cqw` }}
    >
      <span className="h-[0.6em] w-[0.6em] rounded-full bg-[#5cf2c0] shadow-[0_0_6px_#5cf2c0]" />
      {label}
    </span>
  );
}

import { InLayer } from "./depth";

export function OwnerHere({ state, name }: { state: OwnerState; name: string }) {
  if (state === "desk") {
    const [x, y, w] = OWNER_SEAT;
    return (
      <InLayer at="upper">
        <div aria-hidden data-fx="owner" data-owner="desk" className="fx-prop-in pointer-events-none absolute inset-0">
          <Chip at={[x + w / 2, y - 30]} label={`${name} · at work`} />
        </div>
      </InLayer>
    );
  }
  if (state !== "break") return null;
  const [x, y] = LOUNGE.chair;
  const r = 28;
  const cup = LOUNGE.cup;
  return (
    <InLayer at="floor">
    <div aria-hidden data-fx="owner" data-owner="break" className="fx-prop-in pointer-events-none absolute inset-0">
      {/* The projection: a soft cone of light from the seat up to the figure. */}
      <div className="fx-holo-cone absolute" style={{ ...box(x - r * 1.1, y, r * 2.2, r * 1.9), clipPath: "polygon(18% 0, 82% 0, 100% 100%, 0 100%)", background: "linear-gradient(180deg, rgba(120,230,255,0.35), rgba(0,160,255,0.04))" }} />
      <div className="fx-holo-float absolute" style={box(x - r, y - r * 1.6, r * 2, r * 2)}>
        <div className="absolute inset-0 overflow-hidden rounded-full" style={{ boxShadow: "0 0 10px 2px rgba(0,200,255,0.75), inset 0 0 8px rgba(0,200,255,0.6)", border: "1.5px solid #8ff3ff" }}>
          <img src="/assets/studio/design/owner.webp" alt="" draggable={false} className="h-full w-full object-cover" style={{ filter: "saturate(0.75) brightness(1.1)", opacity: 0.88 }} />
          <div className="fx-holo-scan absolute inset-0" style={{ background: "repeating-linear-gradient(180deg, rgba(150,240,255,0.18) 0 1px, transparent 1px 3px)", mixBlendMode: "screen" }} />
        </div>
        <span className="fx-holo-ring absolute rounded-full" style={{ inset: "-14%", border: "1px solid rgba(143,243,255,0.6)" }} />
      </div>
      <Chip at={[x, y - r * 1.6 - 26]} label={`${name} · coffee break`} />
      <div className="absolute" style={box(cup[0] - 10, cup[1] - 13, 20, 20)}>
        <svg viewBox="0 0 14 14" className="absolute inset-0 h-full w-full">
          <path d="M2 4h8l-1 8.4a1.4 1.4 0 0 1-1.4 1.2H4.4A1.4 1.4 0 0 1 3 12.4z" fill="#f2f6fb" stroke="#8aa4bd" strokeWidth=".5" />
          <path d="M10 6h1.4a1.6 1.6 0 0 1 0 3.2H9.6" fill="none" stroke="#f2f6fb" strokeWidth="1.1" />
        </svg>
        {[0, 1, 2].map((i) => (
          <span key={i} className="fx-steam absolute rounded-full" style={{ left: `${22 + i * 18}%`, top: "-50%", width: "14%", height: "60%", background: "linear-gradient(transparent, rgba(255,255,255,0.75))", filter: "blur(0.6px)", animationDelay: `${i * 0.45}s` }} />
        ))}
      </div>
    </div>
    </InLayer>
  );
}

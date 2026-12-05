import { box } from "../../pages/office/geometry";

/**
 * The owner in his own office, as a hologram of his photo: at the executive desk while he is active at this
 * PC, on the lounge armchair with a coffee during a short break, nowhere when he is away. Driven only by
 * /api/presence (Windows' last input).
 */

export type OwnerState = "desk" | "break" | "away" | "unknown";

type Spot = { at: [number, number]; r: number; cup?: [number, number] };

/** The executive chair in the Owner's Cabin, and the left lounge armchair with the table's cup spot. */
const SPOTS: Record<"desk" | "break", Spot> = {
  desk: { at: [250, 150], r: 17 },
  break: { at: [496, 612], r: 19, cup: [556, 640] },
};

export function OwnerHere({ state, name }: { state: OwnerState; name: string }) {
  if (state !== "desk" && state !== "break") return null;
  const s = SPOTS[state];
  const [x, y] = s.at;
  return (
    <div aria-hidden data-fx="owner" data-owner={state} className="fx-prop-in pointer-events-none absolute inset-0">
      {/* The projection: a soft cone of light from the seat up to the figure. */}
      <div className="fx-holo-cone absolute" style={{ ...box(x - s.r * 1.1, y, s.r * 2.2, s.r * 1.9), clipPath: "polygon(18% 0, 82% 0, 100% 100%, 0 100%)", background: "linear-gradient(180deg, rgba(120,230,255,0.35), rgba(0,160,255,0.04))" }} />
      <div className="fx-holo-float absolute" style={box(x - s.r, y - s.r * 1.6, s.r * 2, s.r * 2)}>
        <div className="absolute inset-0 overflow-hidden rounded-full" style={{ boxShadow: "0 0 10px 2px rgba(0,200,255,0.75), inset 0 0 8px rgba(0,200,255,0.6)", border: "1.5px solid #8ff3ff" }}>
          <img src="/assets/studio/design/owner.webp" alt="" draggable={false} className="h-full w-full object-cover" style={{ filter: "saturate(0.75) brightness(1.1)", opacity: 0.88 }} />
          <div className="fx-holo-scan absolute inset-0" style={{ background: "repeating-linear-gradient(180deg, rgba(150,240,255,0.18) 0 1px, transparent 1px 3px)", mixBlendMode: "screen" }} />
        </div>
        <span className="fx-holo-ring absolute rounded-full" style={{ inset: "-14%", border: "1px solid rgba(143,243,255,0.6)" }} />
      </div>
      <span
        className="absolute flex items-center justify-center whitespace-nowrap rounded-full border border-cyan/60 bg-[#06223d]/85 font-semibold text-[#bff4ff]"
        style={{ ...box(x - 30, y - s.r * 1.6 - 13, 60, 10), fontSize: "0.62cqw" }}
      >
        {name} · {state === "desk" ? "at work" : "coffee break"}
      </span>
      {s.cup && (
        <div className="absolute" style={box(s.cup[0] - 7, s.cup[1] - 9, 14, 14)}>
          <svg viewBox="0 0 14 14" className="absolute inset-0 h-full w-full">
            <path d="M2 4h8l-1 8.4a1.4 1.4 0 0 1-1.4 1.2H4.4A1.4 1.4 0 0 1 3 12.4z" fill="#f2f6fb" stroke="#8aa4bd" strokeWidth=".5" />
            <path d="M10 6h1.4a1.6 1.6 0 0 1 0 3.2H9.6" fill="none" stroke="#f2f6fb" strokeWidth="1.1" />
          </svg>
          {[0, 1, 2].map((i) => (
            <span key={i} className="fx-steam absolute rounded-full" style={{ left: `${22 + i * 18}%`, top: "-50%", width: "14%", height: "60%", background: "linear-gradient(transparent, rgba(255,255,255,0.75))", filter: "blur(0.6px)", animationDelay: `${i * 0.45}s` }} />
          ))}
        </div>
      )}
    </div>
  );
}

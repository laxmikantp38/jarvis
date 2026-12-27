import { useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";
import type { LiveEvent } from "../../lib/types";
import { H, LOUNGE, ROOM, SCENE_ART, W, box } from "../../pages/office/geometry";
import { InLayer } from "./depth";
import type { Depth } from "./depth";
import type { OwnerState } from "./OwnerHere";

/**
 * The office broken into its elements, each moving on its own real cause: plants sway in a slow breeze, the
 * city's windows twinkle, the owner's lamp and world map light while he is at his desk, the map flashes
 * when someone reports to him (green) or asks for an approval (amber), the lounge brightens during a
 * meeting, its ring quickens while anyone works, and the whole floor dims while the system is paused.
 */

type Rect = [number, number, number, number];
const FEATHER = "radial-gradient(ellipse closest-side, #000 70%, transparent 100%)";

/** A crop of the scene art at its own place; only its transform changes. */
function Cut({ r, className, style }: { r: Rect; className: string; style?: CSSProperties }) {
  const [x, y, w, h] = r;
  return (
    <div
      aria-hidden
      className={`pointer-events-none absolute ${className}`}
      style={{
        ...box(x, y, w, h),
        backgroundImage: `url(${SCENE_ART})`,
        backgroundSize: `${(W / w) * 100}% ${(H / h) * 100}%`,
        backgroundPosition: `${(x / (W - w)) * 100}% ${(y / (H - h)) * 100}%`,
        WebkitMaskImage: FEATHER,
        maskImage: FEATHER,
        ...style,
      }}
    />
  );
}

/** The potted plants: the leafy part only (the pot stays still), swaying about where the stem meets the pot. */
export const PLANTS: { r: Rect; s: number }[] = [
  { r: [0, 0, 125, 165], s: 7.5 },
  { r: [1545, 0, 127, 165], s: 8.4 },
  { r: [620, 128, 100, 108], s: 9.4 },
  { r: [965, 128, 110, 108], s: 8.1 },
  { r: [10, 362, 130, 122], s: 6.8 },
  { r: [1530, 365, 130, 120], s: 7.9 },
  { r: [0, 665, 165, 175], s: 8.8 },
  { r: [1555, 708, 117, 132], s: 7.2 },
  { r: [795, 714, 95, 76], s: 6.4 },
];

/** City windows behind the glass, deterministic so a re-render never reshuffles them. */
const WINDOWS = Array.from({ length: 34 }, (_, i) => ({ x: 690 + ((i * 53) % 320), y: 105 + ((i * 37) % 165), d: (i * 0.73) % 5, s: 2.6 + ((i * 7) % 5) * 0.7 }));

const OWNER_LAMP: [number, number] = [154, 145];
const OWNER_MAP: Rect = [250, 80, 170, 85];

type Flash = { kind: "report" | "ask"; n: number } | null;

/** A short flash on the owner's map for a fresh report or approval request. */
function useOwnerFlash(event: LiveEvent | null): Flash {
  const [flash, setFlash] = useState<Flash>(null);
  const seen = useRef(0);
  useEffect(() => {
    if (!event || event.id <= seen.current) return;
    const first = seen.current === 0;
    seen.current = event.id;
    if (first && !(Date.now() - Date.parse(event.at) < 15_000)) return;
    const kind = event.type === "approval.requested" ? "ask" : event.type === "agent.completed" && event.member !== "chief" ? "report" : null;
    if (!kind) return;
    setFlash({ kind, n: event.id });
    const t = window.setTimeout(() => setFlash((f) => (f?.n === event.id ? null : f)), 2600);
    return () => window.clearTimeout(t);
  }, [event]);
  return flash;
}

function Glow({ at, r, colour, className, style }: { at: [number, number]; r: number; colour: string; className: string; style?: CSSProperties }) {
  return <div aria-hidden className={`pointer-events-none absolute rounded-full ${className}`} style={{ ...box(at[0] - r, at[1] - r, r * 2, r * 2), background: `radial-gradient(circle closest-side, ${colour}, transparent)`, mixBlendMode: "screen", ...style }} />;
}

/** The depth layer of each plant in PLANTS, by index: the edge pots nearest, the balcony pair upstairs. */
const PLANT_DEPTH: Depth[] = ["edge", "edge", "upper", "upper", "edge", "edge", "edge", "edge", "floor"];

export function Elements({ owner, signal, busy, meeting, paused }: { owner: OwnerState | null; signal: LiveEvent | null; busy: boolean; meeting: boolean; paused: boolean }) {
  const flash = useOwnerFlash(signal);
  const home = owner === "desk";
  return (
    <div aria-hidden data-fx="elements" className="pointer-events-none absolute inset-0">
      {PLANTS.map((p, i) => (
        <InLayer key={i} at={PLANT_DEPTH[i] ?? "edge"}>
          <Cut r={p.r} className="fx-plant" style={{ animationDuration: `${p.s}s`, animationDelay: `${-i * 1.3}s` }} />
        </InLayer>
      ))}
      <InLayer at="back">
        {WINDOWS.map((w, i) => (
          <span key={i} className="fx-window absolute rounded-[1px]" style={{ ...box(w.x, w.y, 3.2, 2.4), background: "#ffe9b0", boxShadow: "0 0 3px #ffd27a", animationDelay: `${w.d}s`, animationDuration: `${w.s}s` }} />
        ))}
      </InLayer>
      <InLayer at="upper">
      <Glow at={OWNER_LAMP} r={home ? 40 : 24} colour={home ? "rgba(255,214,150,0.55)" : "rgba(255,214,150,0.18)"} className="fx-lamp" style={{ transition: "all 1.2s ease" }} />
      <div
        data-fx="owner-map"
        data-flash={flash?.kind ?? ""}
        key={flash?.n ?? "map"}
        className={`absolute rounded-md ${flash ? "fx-map-flash" : home ? "fx-map-on" : ""}`}
        style={{ ...box(...OWNER_MAP), background: `radial-gradient(ellipse closest-side, ${flash?.kind === "ask" ? "rgba(255,181,71,0.55)" : flash ? "rgba(92,242,192,0.55)" : "rgba(255,200,120,0.35)"}, transparent)`, mixBlendMode: "screen", opacity: flash || home ? undefined : 0, transition: "opacity 1.2s ease" }}
      />
      </InLayer>
      <InLayer at="floor">
      <div data-fx="meeting-room" className="absolute rounded-2xl" style={{ ...box(...ROOM.meeting), background: "radial-gradient(ellipse at 50% 60%, rgba(160,230,255,0.22), transparent 70%)", mixBlendMode: "screen", opacity: meeting ? 1 : 0, transition: "opacity 1.2s ease" }} />
      </InLayer>
      <InLayer at="floor">
      <div data-fx="lounge-ring" className="fx-ring absolute rounded-[50%]" style={{ ...box(...LOUNGE.ring), border: "2px solid rgba(25,211,255,0.75)", boxShadow: "0 0 14px rgba(25,211,255,0.6), inset 0 0 10px rgba(25,211,255,0.4)", animationDuration: busy ? "1.6s" : "5s" }} />
      </InLayer>
      <InLayer at="top">
        <div data-fx="paused" className="absolute inset-0 bg-[#020812]" style={{ opacity: paused ? 0.38 : 0, transition: "opacity 1.5s ease" }} />
      </InLayer>
    </div>
  );
}

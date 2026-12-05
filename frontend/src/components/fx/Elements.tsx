import { useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";
import type { LiveEvent } from "../../lib/types";
import { H, W, box } from "../../pages/office/geometry";
import type { OwnerState } from "./OwnerHere";

/**
 * The office broken into its elements, each moving on its own real cause: plants sway in a slow breeze, the
 * city's windows twinkle, the owner's lamp and world map light while he is at his desk, the map flashes
 * when someone reports to him (green) or asks for an approval (amber), the meeting room brightens during a
 * meeting, the lounge ring quickens while anyone works, and the whole floor dims while the system is paused.
 */

type Rect = [number, number, number, number];
const SCENE = "/assets/studio/design/office-scene.webp";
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
        backgroundImage: `url(${SCENE})`,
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
  { r: [2, 4, 108, 128], s: 7.5 },
  { r: [1000, 8, 100, 126], s: 8.4 },
  { r: [2, 284, 82, 98], s: 6.8 },
  { r: [1008, 292, 92, 96], s: 7.9 },
  { r: [0, 538, 112, 132], s: 8.8 },
  { r: [1022, 520, 80, 136], s: 7.2 },
  { r: [412, 108, 76, 72], s: 9.4 },
  { r: [648, 108, 76, 72], s: 8.1 },
  { r: [545, 582, 58, 42], s: 6.4 },
];

/** City windows behind the glass, deterministic so a re-render never reshuffles them. */
const WINDOWS = Array.from({ length: 26 }, (_, i) => ({ x: 478 + ((i * 53) % 210), y: 112 + ((i * 37) % 78), d: (i * 0.73) % 5, s: 2.6 + ((i * 7) % 5) * 0.7 }));

const OWNER_LAMP: [number, number] = [153, 131];
const OWNER_MAP: Rect = [188, 108, 92, 50];
const MANAGER_LAMP: [number, number] = [128, 546];
const MEETING_ROOM: Rect = [735, 92, 330, 120];
const LOUNGE_RING: Rect = [385, 664, 370, 44];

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

export function Elements({ owner, signal, busy, meeting, paused }: { owner: OwnerState | null; signal: LiveEvent | null; busy: boolean; meeting: boolean; paused: boolean }) {
  const flash = useOwnerFlash(signal);
  const home = owner === "desk";
  return (
    <div aria-hidden data-fx="elements" className="pointer-events-none absolute inset-0">
      {PLANTS.map((p, i) => (
        <Cut key={i} r={p.r} className="fx-plant" style={{ animationDuration: `${p.s}s`, animationDelay: `${-i * 1.3}s` }} />
      ))}
      {WINDOWS.map((w, i) => (
        <span key={i} className="fx-window absolute rounded-[1px]" style={{ ...box(w.x, w.y, 2.2, 1.6), background: "#ffe9b0", boxShadow: "0 0 3px #ffd27a", animationDelay: `${w.d}s`, animationDuration: `${w.s}s` }} />
      ))}
      <Glow at={OWNER_LAMP} r={home ? 26 : 16} colour={home ? "rgba(255,214,150,0.55)" : "rgba(255,214,150,0.18)"} className="fx-lamp" style={{ transition: "all 1.2s ease" }} />
      <Glow at={MANAGER_LAMP} r={16} colour="rgba(255,214,150,0.3)" className="fx-lamp" style={{ animationDelay: "-1.4s" }} />
      <div
        data-fx="owner-map"
        data-flash={flash?.kind ?? ""}
        key={flash?.n ?? "map"}
        className={`absolute rounded-md ${flash ? "fx-map-flash" : home ? "fx-map-on" : ""}`}
        style={{ ...box(...OWNER_MAP), background: `radial-gradient(ellipse closest-side, ${flash?.kind === "ask" ? "rgba(255,181,71,0.55)" : flash ? "rgba(92,242,192,0.55)" : "rgba(255,200,120,0.35)"}, transparent)`, mixBlendMode: "screen", opacity: flash || home ? undefined : 0, transition: "opacity 1.2s ease" }}
      />
      <div data-fx="meeting-room" className="absolute rounded-2xl" style={{ ...box(...MEETING_ROOM), background: "radial-gradient(ellipse at 50% 30%, rgba(160,230,255,0.22), transparent 70%)", mixBlendMode: "screen", opacity: meeting ? 1 : 0, transition: "opacity 1.2s ease" }} />
      <div data-fx="lounge-ring" className="fx-ring absolute rounded-[50%]" style={{ ...box(...LOUNGE_RING), border: "2px solid rgba(25,211,255,0.75)", boxShadow: "0 0 14px rgba(25,211,255,0.6), inset 0 0 10px rgba(25,211,255,0.4)", animationDuration: busy ? "1.6s" : "5s" }} />
      <div data-fx="paused" className="absolute inset-0 bg-[#020812]" style={{ opacity: paused ? 0.38 : 0, transition: "opacity 1.5s ease" }} />
    </div>
  );
}

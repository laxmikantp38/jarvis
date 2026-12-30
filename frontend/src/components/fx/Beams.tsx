import { useEffect, useRef, useState } from "react";
import type { LiveEvent } from "../../lib/types";

/**
 * Lines of light across the office for real hand-offs: from the assistant's globe to whoever is given work,
 * and from whoever finishes to the owner. Driven only by live events; nothing is drawn without one.
 */

export type Pt = [number, number];
export type BeamKind = "assign" | "report";
export interface Beam { id: number; kind: BeamKind; key: string }

/** The beam a live event calls for, or none. */
export function beamFor(event: LiveEvent | null): Omit<Beam, "id"> | null {
  if (!event?.member || event.member === "chief") return null;
  if (event.type === "task.assigned") return { kind: "assign", key: event.member };
  if (event.type === "agent.completed") return { kind: "report", key: event.member };
  return null;
}

/** A gentle arc between two points, bowed upwards so it reads as a link rather than a ruler line. */
export function arc([x1, y1]: Pt, [x2, y2]: Pt): string {
  return `M${x1} ${y1} Q${(x1 + x2) / 2} ${Math.min(y1, y2) - Math.max(40, Math.abs(x2 - x1) * 0.18)} ${x2} ${y2}`;
}

const LIFE_MS = 3600;
const FRESH_MS = 15_000;
const COLOUR: Record<BeamKind, [string, string]> = { assign: ["var(--accent)", "#ffffff"], report: ["#5cf2c0", "#f0fff9"] };

/** Collects a beam per new event and lets each fade after a few seconds. */
export function useBeams(event: LiveEvent | null): Beam[] {
  const [beams, setBeams] = useState<Beam[]>([]);
  const seen = useRef(0);
  const timers = useRef<number[]>([]);
  useEffect(() => () => timers.current.forEach((t) => window.clearTimeout(t)), []);
  useEffect(() => {
    if (!event || event.id <= seen.current) return;
    const first = seen.current === 0;
    seen.current = event.id;
    // An event that was already there when the page opened is history, not a hand-off happening now.
    if (first && !(Date.now() - Date.parse(event.at) < FRESH_MS)) return;
    const found = beamFor(event);
    if (!found) return;
    const beam = { ...found, id: event.id };
    setBeams((all) => [...all.slice(-5), beam]);
    timers.current.push(window.setTimeout(() => setBeams((all) => all.filter((x) => x.id !== beam.id)), LIFE_MS));
  }, [event]);
  return beams;
}

/** `place` says where somebody sits; `core` is the globe. */
export function Beams({ beams, core, owner, place }: { beams: Beam[]; core: Pt; owner: Pt; place: (key: string) => Pt | null }) {
  if (beams.length === 0) return null;
  return (
    <svg aria-hidden data-fx="beams" className="pointer-events-none absolute left-0 top-0" width={2048} height={1152} viewBox="0 0 2048 1152">
      {beams.map((b) => {
        const seat = place(b.key);
        if (!seat) return null;
        const [from, to] = b.kind === "assign" ? [core, seat] : [seat, owner];
        const d = arc(from, to);
        const [c, hot] = COLOUR[b.kind];
        return (
          <g key={b.id} data-beam={b.kind} className="fx-beam" style={{ filter: `drop-shadow(0 0 7px ${c})` }}>
            <path d={d} pathLength={100} fill="none" stroke={c} strokeOpacity={0.55} strokeWidth={4} className="fx-beam-trail" />
            <path d={d} pathLength={100} fill="none" stroke={hot} strokeWidth={6} strokeLinecap="round" className="fx-beam-pulse" />
            <circle cx={to[0]} cy={to[1]} r={18} fill="none" stroke={hot} strokeWidth={4} className="fx-beam-land" />
          </g>
        );
      })}
    </svg>
  );
}

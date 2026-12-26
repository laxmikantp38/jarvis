import { useEffect, useRef, useState } from "react";
import type { LiveEvent } from "../../lib/types";
import { H, PERSON, ROOM, W } from "../../pages/office/geometry";

/**
 * Lines of light across the office for real hand-offs: when the chief gives someone work, a beam runs from
 * the core to their cabin; when someone finishes or answers, a beam runs from their cabin to the owner's
 * cabin. Driven only by live events; nothing is drawn without one.
 */

type Pt = [number, number];
export type BeamKind = "assign" | "report";

export interface Beam {
  id: number;
  kind: BeamKind;
  from: Pt;
  to: Pt;
}

/** The core the chief speaks from, and the owner's cabin. */
const CORE: Pt = [840, 430];
const OWNER: Pt = [ROOM.owner[0] + ROOM.owner[2] / 2, ROOM.owner[1] + ROOM.owner[3] * 0.62];

const cabinOf = (key: string): Pt | null => {
  const c = PERSON[key];
  return c ? [c[0] + c[2] / 2, c[1] + c[3] * 0.35] : null;
};

/** The beam a live event calls for, or none. */
export function beamFor(event: LiveEvent | null): Omit<Beam, "id"> | null {
  if (!event || !event.member || event.member === "chief") return null;
  const cabin = cabinOf(event.member);
  if (!cabin) return null;
  if (event.type === "task.assigned") return { kind: "assign", from: CORE, to: cabin };
  if (event.type === "agent.completed") return { kind: "report", from: cabin, to: OWNER };
  return null;
}

/** A gentle arc between two points, bowed upwards so it reads as a link rather than a ruler line. */
export function arc([x1, y1]: Pt, [x2, y2]: Pt): string {
  const mx = (x1 + x2) / 2;
  const my = Math.min(y1, y2) - Math.max(40, Math.abs(x2 - x1) * 0.18);
  return `M${x1} ${y1} Q${mx} ${my} ${x2} ${y2}`;
}

const LIFE_MS = 3600;
const FRESH_MS = 15_000;
const COLOUR: Record<BeamKind, [string, string]> = { assign: ["#19d3ff", "#e9fcff"], report: ["#5cf2c0", "#f0fff9"] };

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
    const age = Date.now() - Date.parse(event.at);
    if (first && !(age < FRESH_MS)) return;
    const b = beamFor(event);
    if (!b) return;
    const beam = { ...b, id: event.id };
    setBeams((all) => [...all.slice(-5), beam]);
    timers.current.push(window.setTimeout(() => setBeams((all) => all.filter((x) => x.id !== beam.id)), LIFE_MS));
  }, [event]);
  return beams;
}

export function Beams({ beams }: { beams: Beam[] }) {
  if (beams.length === 0) return null;
  return (
    <svg aria-hidden data-fx="beams" className="pointer-events-none absolute inset-0 h-full w-full" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none">
      <defs>
        <filter id="beam-glow" x="-20%" y="-20%" width="140%" height="140%">
          <feGaussianBlur stdDeviation="3.5" result="b" />
          <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
        </filter>
      </defs>
      {beams.map((b) => {
        const d = arc(b.from, b.to);
        const [c, hot] = COLOUR[b.kind];
        return (
          <g key={b.id} data-beam={b.kind} className="fx-beam" filter="url(#beam-glow)">
            <path d={d} pathLength={100} fill="none" stroke={c} strokeOpacity={0.55} strokeWidth={3} className="fx-beam-trail" />
            <path d={d} pathLength={100} fill="none" stroke={hot} strokeWidth={5} strokeLinecap="round" className="fx-beam-pulse" />
            <path d={d} pathLength={100} fill="none" stroke={c} strokeWidth={3} strokeLinecap="round" className="fx-beam-pulse" style={{ animationDelay: ".35s" }} />
            <circle cx={b.to[0]} cy={b.to[1]} r={12} fill="none" stroke={hot} strokeWidth={3} className="fx-beam-land" />
          </g>
        );
      })}
    </svg>
  );
}

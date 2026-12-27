import type { CSSProperties } from "react";
import { PEOPLE, at } from "../../pages/office/seats";
import type { FigureSpec, System } from "../../pages/office/seats";

/**
 * One person at their desk, cut out of the design (scripts/office_designs.py) and moving like somebody relaxed:
 * breathing, shifting in the chair, looking around, blinking; at work, with their eyes on the screen. Only
 * transforms and opacity change, so nothing is ever laid out again. Everyone has their own rhythm, so no two
 * move together.
 */

/** Bumped whenever scripts/office_designs.py makes new cut-outs. */
export const ART_VERSION = "3";
export const artUrl = (system: System, file: string) => `/assets/studio/offices/${system}/${file}.webp?v=${ART_VERSION}`;

/** Which way each person's screen is, so a glance at work goes the right way (1 is to the right). */
const LEFT_SCREEN: Record<System, string[]> = { windows: [], mac: ["owner", "assistant", "engineer"] };
const RHYTHM: Record<string, number> = { owner: 0, assistant: 1, growth: 2, engineer: 3, qa: 4, manager: 5, producer: 6 };

/** A place inside a box, both in the design's pixels. */
const inside = (r: number[], b: number[]): CSSProperties => at([r[0] - b[0], r[1] - b[1], r[2], r[3]]);
const about = (p: number[], b: number[]) => `${p[0] - b[0]}px ${p[1] - b[1]}px`;

function Lids({ f }: { f: FigureSpec }) {
  const [w, h] = f.lid;
  return (
    <>
      {f.eyes.map((e, i) => (
        <span key={i} className="life-blink absolute" style={{ ...inside([e[0] - w / 2, e[1] - h / 2, w, h], f.head), background: `rgb(${f.skin.join(",")})`, borderRadius: "50% 50% 45% 45%", borderBottom: "1px solid rgba(20,10,8,0.85)" }} />
      ))}
    </>
  );
}

export function Figure({ system, memberKey, busy = false, talking = false, still = false }: { system: System; memberKey: string; busy?: boolean; talking?: boolean; still?: boolean }) {
  const f = PEOPLE[system][memberKey];
  if (!f) return null;
  const n = RHYTHM[memberKey] ?? 0;
  const life = {
    "--side": LEFT_SCREEN[system].includes(memberKey) ? -1 : 1,
    "--late": `${-n * 3.7}s`,
    "--breath": `${4.4 + (n % 4) * 0.45}s`,
    "--shift": `${23 + n * 2.3}s`,
    "--look": `${(busy ? 9 : 14) + n * 1.1}s`,
    "--blink": `${4.3 + (n % 5) * 0.8}s`,
  } as CSSProperties;
  const mood = still ? "still" : talking ? "talking" : busy ? "busy" : "relaxed";
  return (
    <div aria-hidden data-figure-of={memberKey} data-mood={mood} className="life pointer-events-none absolute inset-0" style={life}>
      <div className="life-shift absolute" style={{ ...at(f.body), transformOrigin: about(f.seat, f.body) }}>
        <div className="life-breathe absolute inset-0" style={{ transformOrigin: about(f.seat, f.body) }}>
          <img alt="" draggable={false} src={artUrl(system, `${memberKey}-body`)} className="absolute inset-0 h-full w-full" />
          <div className="life-look absolute" style={{ ...inside(f.head, f.body), transformOrigin: about(f.neck, f.head) }}>
            <img alt="" draggable={false} src={artUrl(system, `${memberKey}-head`)} className="absolute inset-0 h-full w-full" />
            <Lids f={f} />
          </div>
        </div>
      </div>
    </div>
  );
}

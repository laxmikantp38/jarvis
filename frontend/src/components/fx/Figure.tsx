import type { CSSProperties } from "react";
import { PEOPLE, at } from "../../pages/office/seats";
import type { FigureSpec, System } from "../../pages/office/seats";
import { Mouth } from "./Mouth";

/**
 * One person at their desk, cut out of the design (scripts/office_designs.py) and moving like somebody relaxed:
 * breathing, shifting in the chair, looking around, blinking; at work, typing with their eyes on the screen. Only
 * transforms and opacity change, so nothing is ever laid out again. Everyone has their own rhythm, so no two
 * move together.
 */

/** Bumped whenever scripts/office_designs.py makes new cut-outs. */
export const ART_VERSION = "16";
export const artUrl = (system: System, file: string) => `/assets/studio/offices/${system}/${file}.webp?v=${ART_VERSION}`;

/** Which way each person's screen is, so a glance at work goes the right way (1 is to the right). */
const LEFT_SCREEN: Record<System, string[]> = { windows: [], mac: ["owner", "assistant", "engineer"] };
/** Where the hands are, in shares of the body's picture. */
const HANDS: Record<System, Record<string, number[]>> = {
  windows: {} /* behind their laptops */,
  mac: { owner: [0.5, 0.82, 0.35, 0.17], assistant: [0.3, 0.82, 0.4, 0.16], engineer: [0.5, 0.82, 0.45, 0.16], growth: [0.3, 0.8, 0.32, 0.2], manager: [0.3, 0.8, 0.36, 0.18], qa: [0.08, 0.7, 0.6, 0.28], producer: [0, 0.82, 0.2, 0.17] },
};
const RHYTHM: Record<string, number> = { owner: 0, assistant: 1, growth: 2, engineer: 3, qa: 4, manager: 5, producer: 6 };

/** The personal assistant is the lively one: her own moves (life.css), and quicker ones. */
const LIVELY = "assistant";
const HER_MOVES = {
  "--shift-name": "life-shift-lively",
  "--look-name": "life-look-lively",
  "--busy-name": "life-look-busy-lively",
  "--talk-name": "life-talk-lively",
  "--talk-shift-name": "life-shift-to-him",
  "--shift": "15s",
  "--breath": "3.9s",
};

/** A place inside a box, both in the design's pixels. */
const inside = (r: number[], b: number[]): CSSProperties => at([r[0] - b[0], r[1] - b[1], r[2], r[3]]);
const about = (p: number[], b: number[]) => `${p[0] - b[0]}px ${p[1] - b[1]}px`;

const SOFT = "radial-gradient(ellipse 50% 50% at 50% 50%, #000 62%, transparent 100%)";

/** A closed lid in somebody's own skin colour, darker at the crease and at the lashes. */
const lidOf = (skin: number[]) => {
  const c = `rgb(${skin.join(",")})`;
  return `linear-gradient(color-mix(in srgb, ${c} 80%, #6b3018), ${c} 45%, ${c} 78%, color-mix(in srgb, ${c} 66%, #4a2014))`;
};

/** A large face: the lid is shaded and has its lashes. */
export function Eyelids({ eyes, body, slant, shade, line = 1.8 }: { eyes: number[][]; body: number[]; slant: number; shade: string; line?: number }) {
  return eyes.map(([x, y, w, h = w / 2]) => (
    <span key={x} className="life-blink absolute" style={{ ...inside([x - w / 2, y - h / 2, w, h], body), rotate: `${slant}deg` }}>
      <i className="absolute inset-0" style={{ background: shade, maskImage: SOFT, WebkitMaskImage: SOFT }} />
      <i className="absolute" style={{ left: "4%", right: "4%", top: "38%", height: "48%", borderBottom: `${line}px solid rgba(24,12,10,0.9)`, borderRadius: "0 0 50% 50%", filter: "blur(0.25px)" }} />
    </span>
  ));
}

/** How far the head is tipped, in degrees: the line through the eyes. */
const slantOf = (eyes: number[][]) => (eyes.length < 2 ? 0 : (Math.atan2(eyes[1][1] - eyes[0][1], eyes[1][0] - eyes[0][0]) * 180) / Math.PI);

function Lids({ f, winks }: { f: FigureSpec; winks: boolean }) {
  const [w, h] = f.lid;
  return (
    <>
      {f.eyes.map((e, i) => (
        <span key={i} className="life-blink absolute" style={{ ...inside([e[0] - w / 2, e[1] - h / 2, w, h], f.head), background: `rgb(${f.skin.join(",")})`, borderRadius: "50% 50% 45% 45%", borderBottom: "1px solid rgba(20,10,8,0.85)", ...(winks && i === 1 ? { "--blink-name": "life-wink" } : {}) } as CSSProperties} />
      ))}
    </>
  );
}

/** The hands on the keys: the same picture once more, only there, tapping. */
function Hands({ system, memberKey, f }: { system: System; memberKey: string; f: FigureSpec }) {
  const share = HANDS[system][memberKey];
  if (!share) return null;
  const [, , w, h] = f.body;
  const [x, y, hw, hh] = [share[0] * w, share[1] * h, share[2] * w, share[3] * h];
  const mask = "radial-gradient(ellipse closest-side, #000 62%, transparent 100%)";
  return <span data-life="typing" className="life-type absolute" style={{ ...at([x, y, hw, hh]), backgroundImage: `url(${artUrl(system, `${memberKey}-body`)})`, backgroundSize: `${w}px ${h}px`, backgroundPosition: `${-x}px ${-y}px`, WebkitMaskImage: mask, maskImage: mask }} />;
}

/** Somebody in one piece, in talk with whoever sits beside them: they breathe, blink and speak, and stay turned to each other. */
function Calm({ system, memberKey, f, talking, life }: { system: System; memberKey: string; f: FigureSpec; talking: boolean; life: CSSProperties }) {
  const picture = artUrl(system, `${memberKey}-body`);
  return (
    <div aria-hidden data-figure-of={memberKey} data-mood={talking ? "talking" : "relaxed"} className="life pointer-events-none absolute inset-0" style={life}>
      <div className={memberKey === LIVELY ? "life-near absolute" : "absolute"} style={{ ...at(f.body), transformOrigin: about(f.seat, f.body) }}>
        <div className="life-breathe absolute inset-0" style={{ transformOrigin: about(f.seat, f.body) }}>
          <img alt="" draggable={false} src={picture} className="absolute inset-0 h-full w-full" />
          {talking && <Mouth system={system} memberKey={memberKey} picture={picture} size={[f.body[2], f.body[3]]} from={f.body} />}
          <Eyelids eyes={f.eyes.map((e) => [...e, ...f.lid])} body={f.body} slant={slantOf(f.eyes)} shade={lidOf(f.skin)} />
        </div>
      </div>
    </div>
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
    ...(memberKey === LIVELY ? { ...HER_MOVES, "--look": busy ? "8s" : "11s" } : {}),
  } as CSSProperties;
  if (f.calm) return <Calm system={system} memberKey={memberKey} f={f} talking={talking && !still} life={life} />;
  const mood = still ? "still" : talking ? "talking" : busy ? "busy" : "relaxed";
  return (
    <div aria-hidden data-figure-of={memberKey} data-mood={mood} className="life pointer-events-none absolute inset-0" style={life}>
      {memberKey === LIVELY && <span data-life="glow" className="life-glow absolute" style={at([f.head[0] - 60, f.head[1] - 45, f.head[2] + 120, f.head[3] + 150])} />}
      <div className="life-shift absolute" style={{ ...at(f.body), transformOrigin: about(f.seat, f.body) }}>
        <div className="life-breathe absolute inset-0" style={{ transformOrigin: about(f.seat, f.body) }}>
          <img alt="" draggable={false} src={artUrl(system, `${memberKey}-body`)} className="absolute inset-0 h-full w-full" />
          <div className="life-look absolute" style={{ ...inside(f.head, f.body), transformOrigin: about(f.neck, f.head) }}>
            <img alt="" draggable={false} src={artUrl(system, `${memberKey}-head`)} className="absolute inset-0 h-full w-full" />
            {talking && !still && <Mouth system={system} memberKey={memberKey} picture={artUrl(system, `${memberKey}-head`)} size={[f.head[2], f.head[3]]} />}
            {system === "windows" ? <Eyelids eyes={f.eyes.map((e) => [...e, ...f.lid])} body={f.head} slant={slantOf(f.eyes)} shade={lidOf(f.skin)} line={1.1} /> : <Lids f={f} winks={memberKey === LIVELY} />}
          </div>
          {busy && !still && <Hands system={system} memberKey={memberKey} f={f} />}
        </div>
      </div>
    </div>
  );
}

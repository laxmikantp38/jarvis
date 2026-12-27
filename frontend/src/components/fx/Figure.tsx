import type { CSSProperties } from "react";
import { FIGURES, box, pct } from "../../pages/office/geometry";
import type { FigureSpec } from "../../pages/office/geometry";

/**
 * One person at their desk, cut out of the painted scene (scripts/office_scene.py) and moving like somebody
 * relaxed: breathing, shifting in the chair, looking around, blinking. At work they look at their screen and
 * type. Only transforms and opacity change, so nothing is ever laid out or repainted. Everyone has their own
 * rhythm, from their name, so no two move together.
 */

const ART = "/assets/studio/design/people";
/** Bumped whenever scripts/office_scene.py makes new cut-outs. */
const VERSION = "2";
const src = (key: string, part: string) => `${ART}/${key}-${part}.webp?v=${VERSION}`;

/** A place inside a box, both in scene pixels, as percentages of that box. */
function inside(r: number[], [x, y, w, h]: number[]): CSSProperties {
  return { left: pct(r[0] - x, w), top: pct(r[1] - y, h), width: pct(r[2], w), height: pct(r[3], h) };
}
const originIn = (at: number[], [x, y, w, h]: number[]) => `${pct(at[0] - x, w)} ${pct(at[1] - y, h)}`;

/** Which way each person's screen is, so a glance at work goes the right way (1 is to the right). */
const SCREEN_SIDE: Record<string, number> = { engineer: 1, manager: 1, qa: -1, producer: -1, assistant: -1, growth: 1, owner: 1 };
const RHYTHM: Record<string, number> = { owner: 0, assistant: 1, growth: 2, engineer: 3, qa: 4, manager: 5, producer: 6 };

function Lids({ f, b }: { f: FigureSpec; b: number[] }) {
  const [r, g, bl] = f.skin;
  const [w, h] = [9.5, 4.4];
  return (
    <>
      {f.eyes.map((e, i) => (
        <span key={i} className="life-blink absolute" style={{ ...inside([e[0] - w / 2, e[1] - h / 2, w, h], b), background: `rgb(${r},${g},${bl})`, borderRadius: "50% 50% 45% 45%", borderBottom: "1px solid rgba(20,10,8,0.85)" }} />
      ))}
    </>
  );
}

/** The hands on the keys: the same picture once more, only there, tapping. */
function Hands({ memberKey, f }: { memberKey: string; f: FigureSpec }) {
  if (!f.hands) return null;
  const [x, y, w, h] = f.body;
  const [hx, hy, hw, hh] = f.hands;
  const mask = "radial-gradient(ellipse closest-side, #000 62%, transparent 100%)";
  return (
    <span
      data-life="typing"
      className="life-type absolute"
      style={{
        ...inside(f.hands, f.body),
        backgroundImage: `url(${src(memberKey, "body")})`,
        backgroundSize: `${(w / hw) * 100}% ${(h / hh) * 100}%`,
        backgroundPosition: `${((hx - x) / (w - hw)) * 100}% ${((hy - y) / (h - hh)) * 100}%`,
        WebkitMaskImage: mask,
        maskImage: mask,
      }}
    />
  );
}

export function Figure({ memberKey, busy = false, talking = false, still = false }: { memberKey: string; busy?: boolean; talking?: boolean; still?: boolean }) {
  const f = FIGURES[memberKey];
  if (!f) return null;
  const n = RHYTHM[memberKey] ?? 0;
  const life = {
    "--side": SCREEN_SIDE[memberKey] ?? 1,
    "--late": `${-n * 3.7}s`,
    "--breath": `${4.4 + (n % 4) * 0.45}s`,
    "--shift": `${23 + n * 2.3}s`,
    "--look": `${(busy ? 9 : 14) + n * 1.1}s`,
    "--blink": `${4.3 + (n % 5) * 0.8}s`,
  } as CSSProperties;
  const mood = still ? "still" : talking ? "talking" : busy ? "busy" : "relaxed";
  return (
    <div aria-hidden data-figure-of={memberKey} data-mood={mood} className="life pointer-events-none absolute inset-0" style={life}>
      <div className="life-shift absolute" style={{ ...box(...f.body), transformOrigin: originIn(f.seat, f.body) }}>
        <div className="life-breathe absolute inset-0" style={{ transformOrigin: originIn(f.seat, f.body) }}>
          <img alt="" draggable={false} src={src(memberKey, "body")} className="absolute inset-0 h-full w-full" />
          <div className="life-look absolute" style={{ ...inside(f.head, f.body), transformOrigin: originIn(f.neck, f.head) }}>
            <img alt="" draggable={false} src={src(memberKey, "head")} className="absolute inset-0 h-full w-full" />
            <Lids f={f} b={f.head} />
          </div>
          {busy && !still && <Hands memberKey={memberKey} f={f} />}
        </div>
      </div>
      {f.front && <img alt="" draggable={false} src={src(memberKey, "front")} className="absolute" style={box(...f.front)} />}
    </div>
  );
}

/** Steam from the mugs of people who are taking it easy (scene pixels, the rim's middle). */
const MUGS: Record<string, [number, number]> = { engineer: [440, 468], manager: [497, 746], producer: [1252, 742], growth: [1155, 230], owner: [583, 226] };

export function Steam({ memberKey }: { memberKey: string }) {
  const at = MUGS[memberKey];
  if (!at) return null;
  return (
    <div aria-hidden data-life="steam" className="pointer-events-none absolute" style={box(at[0] - 9, at[1] - 22, 18, 22)}>
      {[0, 1].map((i) => (
        <span key={i} className="life-steam absolute bottom-0 rounded-full" style={{ left: `${22 + i * 34}%`, width: "22%", height: "80%", background: "linear-gradient(transparent, rgba(255,255,255,0.4), transparent)", animationDelay: `${i * 1.7}s` }} />
      ))}
    </div>
  );
}

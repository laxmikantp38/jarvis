import { useMemo, useRef } from "react";
import type { CSSProperties } from "react";
import { bgRateOf, easeTo } from "../../lib/stateMap";
import { useAnyEmployeeWorking, useCoreState } from "../../lib/core";
import { useMotion } from "../../lib/motion";
import { LIFE } from "../../pages/office/life";
import { DESIGN_W, at } from "../../pages/office/seats";
import type { Rect, System } from "../../pages/office/seats";
import { drawBgBack, makeBg } from "./bg";
import { useCanvasLoop } from "./canvas";
import { artUrl } from "./Figure";
import { qualityNow } from "./quality";

/** What moves in the room itself. Nothing here is mounted while animations are off. */

const FEATHER = "radial-gradient(ellipse closest-side, #000 66%, transparent 100%)";

/** Light running along the neon, and the city's windows going on and off. */
function Lights({ system }: { system: System }) {
  const bg = useMemo(() => makeBg(LIFE[system].light), [system]);
  const core = useCoreState();
  const working = useAnyEmployeeWorking();
  const live = useRef({ core, working, rate: 0.4, clock: 0 });
  Object.assign(live.current, { core, working });
  const canvas = useCanvasLoop((ctx, w, h, _now, dt) => {
    const st = live.current;
    st.rate = easeTo(st.rate, bgRateOf(st.core, st.working), dt);
    st.clock += dt * st.rate;
    ctx.save();
    ctx.scale(w / bg.spec.vw, h / bg.spec.vh);
    drawBgBack(ctx, bg, st.clock, dt * st.rate, qualityNow(), w / bg.spec.vw);
    ctx.restore();
  }, 15, 1);
  return <canvas ref={canvas} data-fx="room-light" className="absolute left-0 top-0" style={{ width: DESIGN_W, height: 1152 }} />;
}

/** A crop of the room at its own place; only its transform changes. */
function Plant({ system, r, style }: { system: System; r: Rect; style: CSSProperties }) {
  return <span className="fx-plant absolute" style={{ ...at(r), backgroundImage: `url(${artUrl(system, "scene")})`, backgroundSize: `${DESIGN_W}px 1152px`, backgroundPosition: `${-r[0]}px ${-r[1]}px`, WebkitMaskImage: FEATHER, maskImage: FEATHER, ...style }} />;
}

/** Behind the people: lights, and plants in a slow breeze. */
export function RoomBack({ system }: { system: System }) {
  if (!useMotion()) return null;
  return (
    <div aria-hidden data-fx="room" className="pointer-events-none absolute inset-0">
      <Lights system={system} />
      {LIFE[system].plants.map((p, i) => <Plant key={i} system={system} r={p.r} style={{ animationDuration: `${p.s}s`, animationDelay: `${-i * 1.3}s` }} />)}
    </div>
  );
}

/** Beside one person: their screen's light on them while they work, steam from the cup while they do not. */
export function DeskLife({ system, memberKey, busy }: { system: System; memberKey: string; busy: boolean }) {
  const motion = useMotion();
  const [light, cup] = [LIFE[system].screens[memberKey], LIFE[system].cups[memberKey]];
  if (!motion) return null;
  if (busy) {
    if (!light) return null;
    const colour = system === "mac" ? "255,190,130" : "130,225,255";
    return <span aria-hidden data-life="screen" className="office-screen pointer-events-none absolute rounded-full" style={{ ...at([light[0] - 120, light[1] - 100, 240, 200]), background: `radial-gradient(closest-side, rgba(${colour},0.5), rgba(${colour},0.16) 55%, transparent)`, mixBlendMode: "screen" }} />;
  }
  if (!cup) return null;
  return (
    <span aria-hidden data-life="steam" className="pointer-events-none absolute" style={at([cup[0] - 15, cup[1] - 44, 30, 46])}>
      {[0, 1].map((i) => <i key={i} className="life-steam absolute bottom-0 rounded-full" style={{ left: `${22 + i * 34}%`, width: "24%", height: "80%", background: "linear-gradient(transparent, rgba(255,255,255,0.45), transparent)", animationDelay: `${-i * 1.7}s` }} />)}
    </span>
  );
}

/** In front of everybody: a slow band of light, and the room dimmed while the team is paused. */
export function RoomFront({ paused }: { paused: boolean }) {
  const motion = useMotion();
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 overflow-hidden">
      {motion && <div className="fx-sweep absolute inset-y-0 left-0 w-[45%]" style={{ animationDuration: "15s", background: "linear-gradient(100deg, transparent 38%, rgba(200,240,255,0.09) 50%, transparent 62%)" }} />}
      <div data-fx="paused" data-on={paused} className="absolute inset-0 bg-[#020812]" style={{ opacity: paused ? 0.4 : 0, transition: "opacity 1.5s ease" }} />
    </div>
  );
}

import { useEffect, useState } from "react";
import type { CSSProperties } from "react";
import { artUrl } from "../../components/fx/Figure";
import { Speaking } from "../../components/fx/Mouth";
import type { MouthSpec } from "../../components/fx/Mouth";
import { useMotion } from "../../lib/motion";

/** Every angle's mouth, in its picture's own pixels (560 x 500, scripts/office_closeup.py). */
const LIPS: Pick<MouthSpec, "lips" | "chin" | "smiling">[] = [
  { lips: [[300, 324], [323, 323.5], [347, 317], [370, 307], [391, 285]], chin: 385, smiling: true },
  { lips: [[318, 327], [343, 323], [360, 316], [378, 306], [397, 280]], chin: 379 },
  { lips: [[257, 318], [283, 317], [303, 313], [323, 307], [343, 292]], chin: 380 },
  { lips: [[200, 300], [220, 313], [238, 316], [258, 315], [281, 312]], chin: 373 },
  { lips: [[280, 310], [303, 307], [327, 300], [347, 288], [370, 263]], chin: 370, smiling: true },
  { lips: [[253, 277], [277, 273], [293, 269], [312, 262], [331, 245]], chin: 335 },
];
const SIZE: [number, number] = [560, 500];
const between = (least: number, most: number) => least + Math.random() * (most - least);

/** Goes on by itself, each time after a wait of its own. */
function useNow(wait: () => number, step: () => void, on: boolean) {
  useEffect(() => {
    if (!on) return;
    let timer = 0;
    const next = () => { timer = window.setTimeout(() => { step(); next(); }, wait()); };
    next();
    return () => window.clearTimeout(timer);
  }, [on]); // eslint-disable-line react-hooks/exhaustive-deps -- both only read what never changes
}

/** Her face while they talk: another angle every 10 to 15 seconds, blinks at uneven times, a mouth that follows the voice. */
function Face({ speaking }: { speaking: boolean }) {
  const motion = useMotion();
  const [angle, setAngle] = useState(() => Math.floor(Math.random() * LIPS.length));
  const [shut, setShut] = useState(false);
  useNow(() => between(10_000, 15_000), () => setAngle((a) => (a + 1 + Math.floor(Math.random() * (LIPS.length - 1))) % LIPS.length), motion);
  useNow(() => between(2200, 6500), () => { setShut(true); window.setTimeout(() => setShut(false), between(110, 170)); }, motion);
  return (
    <div className="absolute left-0 top-0 origin-top-left" style={{ width: SIZE[0], height: SIZE[1], scale: "var(--fit)" }}>
      {LIPS.map((mouth, i) => {
        const picture = artUrl("windows", `closeup-${i + 1}`);
        return (
          <div key={picture} data-angle={i} data-on={i === angle} className="closeup-angle absolute inset-0">
            <img alt="" draggable={false} src={picture} className="absolute inset-0 h-full w-full" />
            {i === angle && speaking && <Speaking picture={picture} size={SIZE} spec={{ ...mouth, drop: 10, cheek: 8 }} />}
            <img alt="" draggable={false} src={artUrl("windows", `closeup-${i + 1}-shut`)} className="closeup-lids absolute inset-0 h-full w-full" style={{ opacity: shut ? 1 : 0, clipPath: `inset(0 0 ${SIZE[1] - Math.min(...mouth.lips.map((p) => p[1])) + 6}px 0)` }} />
          </div>
        );
      })}
    </div>
  );
}

/** A framed close-up of whoever the owner is talking with, on the left of the desk, for as long as they talk. */
export function CloseUp({ on, name, speaking, left, top }: { on: boolean; name: string; speaking: boolean; left: number; top: number }) {
  const [kept, setKept] = useState(on);
  useEffect(() => {
    if (on) { setKept(true); return; }
    const gone = window.setTimeout(() => setKept(false), 700); // it fades first
    return () => window.clearTimeout(gone);
  }, [on]);
  if (!on && !kept) return null;
  return (
    <div data-testid="close-up" data-on={on} role="img" aria-label={`${name}, close up`} className="closeup pointer-events-none absolute z-10 overflow-hidden rounded-[22px] border-2 bg-[#04101f]"
      style={{ left, top, width: 454, height: 406, "--fit": 0.81, borderColor: speaking ? "#3dffb0" : "#e9b86a", boxShadow: speaking ? "0 0 30px 4px #3dffb088" : "0 10px 40px #000a, 0 0 18px #e9b86a55" } as CSSProperties}>
      <div className="closeup-breath absolute inset-0"><Face speaking={speaking} /></div>
      <span className="absolute bottom-3 left-3 rounded-full bg-[#04101f]/80 px-4 py-[6px] text-[18px] font-semibold leading-none" style={{ color: speaking ? "#3dffb0" : "#ffe2b0" }}>{name}{speaking ? " is speaking" : " is listening"}</span>
    </div>
  );
}

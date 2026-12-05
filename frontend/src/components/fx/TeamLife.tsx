import { useEffect, useRef, useState } from "react";
import type { RefObject } from "react";
import { onFrame } from "../../lib/motion";
import { easeTo, nextWorkPhase, phaseMs } from "../../lib/stateMap";
import type { Phase } from "../../lib/stateMap";
import { H, W, box } from "../../pages/office/geometry";

/**
 * One person's own speed. The target (fast while their own job runs, calm otherwise) is eased over about
 * 0.8 s and applied as the playback rate of every CSS animation inside `ref`, so a change never jumps.
 * `rekey` changes whenever new animations may have mounted (a pose or phase change).
 */
export function useEasedSpeed(ref: RefObject<HTMLElement>, target: number, rekey: string): void {
  const current = useRef(target);
  const applied = useRef(-1);
  useEffect(() => {
    applied.current = -1;
  }, [rekey]);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof el.getAnimations !== "function") return;
    return onFrame((_now, dt) => {
      current.current = easeTo(current.current, target, dt);
      if (applied.current < 0 || Math.abs(current.current - applied.current) > 0.003) {
        const rate = current.current;
        el.getAnimations({ subtree: true }).forEach((a) => {
          a.playbackRate = rate;
        });
        applied.current = rate;
      }
    });
  }, [ref, target]);
}

/**
 * While someone is at work, cycle typing bursts (4-8 s), thinking pauses (2-4 s) and writing notes (3-5 s);
 * planning leans to thinking. Not working: always "typing" is meaningless, so the caller ignores it.
 */
export function useWorkPhase(working: boolean, planning: boolean, seed: number): Phase {
  const [phase, setPhase] = useState<Phase>("typing");
  const draw = useRef(seed);
  useEffect(() => {
    if (!working) return;
    let timer = 0;
    let at: Phase = "typing";
    let step = 0;
    const next = () => {
      draw.current = (draw.current * 1664525 + 1013904223) % 4294967296;
      timer = window.setTimeout(() => {
        if (at === "typing") step += 1;
        at = nextWorkPhase(at, step);
        setPhase(at);
        next();
      }, phaseMs(at, planning, draw.current / 4294967296));
    };
    setPhase("typing");
    next();
    return () => window.clearTimeout(timer);
  }, [working, planning]);
  return phase;
}

export type Stage = "desk" | "leave" | "out" | "seated" | "rise" | "back" | "arrive";

export const FADE_MS = 600;
export const TRANSIT_MS = 1200;

/** The steps a figure takes when a meeting starts (leave, transit, seated) or ends (rise, transit back, arrive). */
export function stagesFor(away: boolean): [Stage, number][] {
  return away
    ? [["leave", FADE_MS], ["out", TRANSIT_MS], ["seated", 0]]
    : [["rise", FADE_MS], ["back", TRANSIT_MS], ["arrive", FADE_MS], ["desk", 0]];
}

/** Where a figure is in its trip between the cabin and the meeting table. */
export function useStage(away: boolean): Stage {
  const [stage, setStage] = useState<Stage>(away ? "seated" : "desk");
  const settled = useRef<Stage>(stage);
  useEffect(() => {
    if ((away && settled.current === "seated") || (!away && settled.current === "desk")) return;
    const steps = stagesFor(away);
    let i = 0;
    let timer = 0;
    const run = () => {
      const [name, ms] = steps[i];
      settled.current = name;
      setStage(name);
      if (ms > 0) {
        i += 1;
        timer = window.setTimeout(run, ms);
      }
    };
    run();
    return () => window.clearTimeout(timer);
  }, [away]);
  return stage;
}

/** What shows for a stage: the cabin figure, the empty-chair patch, the seated figure, the light trail. */
export function showFor(stage: Stage): { figure: boolean; patch: boolean; seated: boolean; trail: "" | "out" | "back" } {
  return {
    figure: stage === "desk" || stage === "arrive",
    patch: stage !== "desk" && stage !== "arrive",
    seated: stage === "seated",
    trail: stage === "out" ? "out" : stage === "back" ? "back" : "",
  };
}

const pct = (n: number, of: number) => `${(n / of) * 100}%`;

/** A glowing point (with a short tail of fainter ones) travelling between two points of the scene. */
export function Trail({ from, to, reverse }: { from: [number, number]; to: [number, number]; reverse: boolean }) {
  const dots = useRef<(HTMLDivElement | null)[]>([]);
  useEffect(() => {
    const [a, b] = reverse ? [to, from] : [from, to];
    dots.current.forEach((el, i) => {
      if (!el || typeof el.animate !== "function") return;
      el.animate(
        [
          { left: pct(a[0], W), top: pct(a[1], H), opacity: 0 },
          { opacity: 1 - i * 0.22, offset: 0.15 },
          { opacity: 1 - i * 0.22, offset: 0.85 },
          { left: pct(b[0], W), top: pct(b[1], H), opacity: 0 },
        ],
        { duration: TRANSIT_MS, delay: i * 70, easing: "ease-in-out", fill: "both" },
      );
    });
  }, [from, to, reverse]);
  return (
    <>
      {[0, 1, 2, 3].map((i) => (
        <div
          key={i}
          ref={(el) => { dots.current[i] = el; }}
          aria-hidden
          data-fx="trail"
          className="pointer-events-none absolute rounded-full"
          style={{
            width: `${(10 - i * 1.6) / W * 100}cqw`,
            height: `${(10 - i * 1.6) / W * 100}cqw`,
            marginLeft: `${-(5 - i * 0.8) / W * 100}cqw`,
            marginTop: `${-(5 - i * 0.8) / W * 100}cqw`,
            opacity: 0,
            background: "radial-gradient(circle, #eaffff 0%, #6fe0ff 45%, rgba(0,160,255,0) 75%)",
            boxShadow: "0 0 10px 3px rgba(80,210,255,0.8)",
          }}
        />
      ))}
    </>
  );
}

/** Three thinking dots above the head. */
export function Dots({ at }: { at: [number, number] }) {
  return (
    <div aria-hidden data-fx="thinking" className="pointer-events-none absolute flex gap-[0.45%]" style={{ ...box(at[0] - 9, at[1] - 5, 18, 6) }}>
      {[0, 1, 2].map((i) => (
        <span key={i} className="fx-dot block rounded-full bg-[#9ff0ff]" style={{ width: `${(3.2 / 18) * 100}%`, aspectRatio: "1", animationDelay: `${i * 0.18}s`, boxShadow: "0 0 5px #6fe0ff" }} />
      ))}
    </div>
  );
}

/** Who is speaking, in order, while the minutes are gathered: one round, two seconds each, then nobody. */
export function useTurn(active: boolean, order: string[]): string {
  const [turn, setTurn] = useState("");
  const key = order.join(",");
  useEffect(() => {
    if (!active || order.length === 0) {
      setTurn("");
      return;
    }
    const began = Date.now();
    const tick = () => {
      const i = Math.floor((Date.now() - began) / 2200);
      setTurn(i < order.length ? order[i] : "");
    };
    tick();
    const t = window.setInterval(tick, 400);
    return () => window.clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, key]);
  return turn;
}

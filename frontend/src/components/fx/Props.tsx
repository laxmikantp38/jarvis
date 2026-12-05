import { useEffect, useState } from "react";
import type { CSSProperties } from "react";
import { W, box } from "../../pages/office/geometry";

/**
 * The small objects that make a free or busy person read as human: a phone being scrolled, a coffee cup
 * lifted to the lips, music notes from the headphones, a thought cloud, a pen writing on a notepad. They
 * are drawn over the painted scene (scene pixels) and never shown unless the person's real state calls
 * for them.
 */

type Pt = [number, number];

export interface PropSpots {
  /** Where a phone is held, in front of the chest. */
  phone: Pt;
  /** Where a cup stands on the desk, and the lips it is lifted to. */
  cup: Pt;
  mouth: Pt;
  /** The headphone ear the notes rise from; none for someone without headphones. */
  ear?: Pt;
  /** Where the notepad lies on the desk. */
  pad: Pt;
  /** Which way the person faces: 1 right, -1 left. */
  face: 1 | -1;
}

export const SPOTS: Record<string, PropSpots> = {
  engineer: { phone: [240, 364], cup: [190, 384], mouth: [222, 338], ear: [198, 312], pad: [196, 380], face: 1 },
  qa: { phone: [893, 364], cup: [948, 384], mouth: [906, 334], ear: [928, 306], pad: [948, 380], face: -1 },
  manager: { phone: [248, 594], cup: [192, 612], mouth: [226, 566], pad: [190, 606], face: 1 },
  producer: { phone: [932, 594], cup: [990, 612], mouth: [948, 562], ear: [968, 530], pad: [988, 606], face: -1 },
};

export type FreeActivity = "phone" | "coffee" | "music" | "look";

/** How long each free-time activity lasts before the person drifts to another (seconds, low and high). */
const FREE_SECONDS: Record<FreeActivity, [number, number]> = { phone: [16, 26], coffee: [8, 12], music: [10, 16], look: [5, 7] };

/** The order a free person drifts through; music only for someone wearing headphones. */
export function freeCycle(headphones: boolean, seed: number): FreeActivity[] {
  const all: FreeActivity[] = headphones ? ["phone", "coffee", "phone", "music", "look"] : ["phone", "coffee", "look", "phone", "look"];
  const turn = seed % all.length;
  return [...all.slice(turn), ...all.slice(0, turn)];
}

/** What a free person is doing right now, changing every so often; nothing while they are not free. */
export function useFreeActivity(free: boolean, headphones: boolean, seed: number): FreeActivity | null {
  const [at, setAt] = useState<FreeActivity | null>(null);
  useEffect(() => {
    if (!free) {
      setAt(null);
      return;
    }
    const cycle = freeCycle(headphones, seed);
    let i = 0;
    let draw = seed;
    let timer = 0;
    const run = () => {
      setAt(cycle[i % cycle.length]);
      draw = (draw * 1664525 + 1013904223) % 4294967296;
      const [lo, hi] = FREE_SECONDS[cycle[i % cycle.length]];
      i += 1;
      timer = window.setTimeout(run, (lo + (hi - lo) * (draw / 4294967296)) * 1000);
    };
    run();
    return () => window.clearTimeout(timer);
  }, [free, headphones, seed]);
  return at;
}

/** Scene pixels as container-relative length, for offsets inside keyframes. */
const cq = (n: number) => `${(n / W) * 100}cqw`;

const FEED = ["#ff7ab6", "#7fd8ff", "#ffd36e", "#9cff9c", "#c9a2ff", "#7fd8ff"];

/** A phone held in front of the chest, its feed scrolling under a moving thumb, its light on the face. */
export function Phone({ s }: { s: PropSpots }) {
  const [x, y] = s.phone;
  return (
    <div aria-hidden data-fx="phone" className="fx-prop-in pointer-events-none absolute" style={box(x - 14, y - 26, 28, 48)}>
      <div className="fx-phone-hold absolute inset-0" style={{ transform: `rotate(${-10 * s.face}deg)` }}>
        <div className="absolute inset-0 rounded-[18%] bg-[#0d1016] shadow-[0_0_6px_rgba(120,220,255,0.55)]" style={{ border: "1px solid #3a4658" }} />
        <div className="absolute overflow-hidden rounded-[12%]" style={{ inset: "7% 9%", background: "#0b1a2c" }}>
          <div className="fx-feed absolute inset-x-0 top-0 flex flex-col gap-[6%] p-[8%]" style={{ height: "200%" }}>
            {[...FEED, ...FEED].map((c, i) => (
              <div key={i} className="flex-1 rounded-[10%]" style={{ background: `linear-gradient(135deg, ${c}, ${c}55)` }} />
            ))}
          </div>
        </div>
        <div className="fx-thumb absolute rounded-full" style={{ right: "-14%", top: "52%", width: "46%", height: "26%", background: "linear-gradient(90deg,#b98466,#d9a988)" }} />
      </div>
      <div className="fx-pop absolute text-center leading-none" style={{ left: `${s.face > 0 ? 70 : -40}%`, top: "-30%", width: "70%", fontSize: cq(14) }}>❤</div>
    </div>
  );
}

/** The phone's glow on the face. */
export function FaceGlow({ at }: { at: Pt }) {
  return <div aria-hidden className="fx-face-glow pointer-events-none absolute rounded-full" style={{ ...box(at[0] - 16, at[1] - 14, 32, 32), background: "radial-gradient(circle closest-side, rgba(140,215,255,0.2), transparent)", mixBlendMode: "screen" }} />;
}

/** A cup on the desk that is picked up, sipped and put down again, steaming. */
export function Coffee({ s }: { s: PropSpots }) {
  const [x, y] = s.cup;
  const style = { ...box(x - 14, y - 20, 28, 28), ["--sip-x" as string]: cq(s.mouth[0] - x), ["--sip-y" as string]: cq(s.mouth[1] - y + 6) } as CSSProperties;
  return (
    <div aria-hidden data-fx="coffee" className="fx-prop-in pointer-events-none absolute" style={style}>
      <div className="fx-sip absolute inset-0">
        <svg viewBox="0 0 14 14" className="absolute inset-0 h-full w-full">
          <path d="M2 4h8l-1 8.4a1.4 1.4 0 0 1-1.4 1.2H4.4A1.4 1.4 0 0 1 3 12.4z" fill="#f2f6fb" stroke="#8aa4bd" strokeWidth=".5" />
          <path d="M10 6h1.4a1.6 1.6 0 0 1 0 3.2H9.6" fill="none" stroke="#f2f6fb" strokeWidth="1.1" />
          <rect x="2.6" y="6.6" width="6.8" height="2" fill="#19c2e6" opacity=".85" />
        </svg>
        {[0, 1, 2].map((i) => (
          <span key={i} className="fx-steam absolute rounded-full" style={{ left: `${22 + i * 18}%`, top: "-40%", width: "14%", height: "50%", background: "linear-gradient(transparent, rgba(255,255,255,0.7))", filter: "blur(0.6px)", animationDelay: `${i * 0.45}s` }} />
        ))}
      </div>
    </div>
  );
}

/** Music notes drifting up from the headphones. */
export function Notes({ at, face }: { at: Pt; face: 1 | -1 }) {
  return (
    <div aria-hidden data-fx="music" className="fx-prop-in pointer-events-none absolute" style={{ ...box(at[0] - 18, at[1] - 44, 36, 44), ["--drift" as string]: cq(-8 * face) } as CSSProperties}>
      {["♪", "♫", "♪"].map((n, i) => (
        <span key={i} className="fx-note absolute font-bold leading-none text-[#8ff3ff]" style={{ left: `${20 + i * 22}%`, bottom: 0, fontSize: cq(15 + (i % 2) * 4), textShadow: "0 0 4px #19d3ff", animationDelay: `${i * 0.6}s` }}>{n}</span>
      ))}
    </div>
  );
}

/** A thought cloud above the head with a lit idea in it, and its trail of small bubbles. */
export function Thought({ at, face }: { at: Pt; face: 1 | -1 }) {
  const [x, y] = at;
  // Behind the head, where the cabin wall leaves room under the name plate.
  const cx = x - 50 * face;
  return (
    <div aria-hidden data-fx="thinking" className="fx-prop-in pointer-events-none absolute inset-0">
      <span className="fx-bubble absolute rounded-full bg-white/80" style={{ ...box(x - 14 * face - 3, y + 22, 6, 6), animationDelay: "0s" }} />
      <span className="fx-bubble absolute rounded-full bg-white/85" style={{ ...box(x - 24 * face - 4, y + 14, 8, 8), animationDelay: ".25s" }} />
      <div className="fx-cloud absolute" style={box(cx - 28, y - 10, 56, 42)}>
        <svg viewBox="0 0 40 30" className="absolute inset-0 h-full w-full">
          <path d="M9 25c-5 0-8-3-7-7 1-3 3-4 6-4 0-5 4-8 9-7 2-4 9-5 12-1 4-1 9 2 8 7 3 1 4 4 2 7-1 3-5 4-8 3-2 3-7 3-9 1-3 2-9 2-13 1z" fill="rgba(240,252,255,0.94)" stroke="#6fe0ff" strokeWidth=".8" />
          <g className="fx-idea">
            <path d="M20 8.5a5 5 0 0 0-3 9v2h6v-2a5 5 0 0 0-3-9z" fill="#ffd54a" stroke="#d29a00" strokeWidth=".5" />
            <rect x="17.4" y="19.6" width="5.2" height="2" rx=".6" fill="#7a8a99" />
          </g>
        </svg>
      </div>
    </div>
  );
}

/** A notepad on the desk with a pen writing lines across it. */
export function Notepad({ s }: { s: PropSpots }) {
  const [x, y] = s.pad;
  return (
    <div aria-hidden data-fx="writing" className="fx-prop-in pointer-events-none absolute" style={{ ...box(x - 22, y - 14, 44, 28), transform: `perspective(120px) rotateX(30deg) rotate(${-8 * s.face}deg)` }}>
      <svg viewBox="0 0 28 18" className="absolute inset-0 h-full w-full">
        <rect x=".5" y=".5" width="27" height="17" rx="1" fill="#fdfaf0" stroke="#b9c3cf" strokeWidth=".5" />
        <rect x=".5" y=".5" width="27" height="2.4" fill="#5fb8e8" />
        {[0, 1, 2, 3].map((i) => (
          <path key={i} className="fx-ink" d={`M3 ${6 + i * 3}q2 -1 4 0t4 0t4 0t4 0t4 0`} fill="none" stroke="#24456b" strokeWidth=".6" style={{ animationDelay: `${i * 0.9}s` }} />
        ))}
      </svg>
      <div className="fx-pen absolute" style={{ left: "10%", top: "-40%", width: "10%", height: "70%" }}>
        <div className="absolute inset-0 origin-bottom rounded-full bg-gradient-to-b from-[#20232a] to-[#4a5262]" style={{ transform: "rotate(28deg)" }} />
      </div>
    </div>
  );
}

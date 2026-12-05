import { useEffect, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { W, box } from "../../pages/office/geometry";

/**
 * The team's monitors as real screens: an editor being typed into, a terminal, a test run, a social
 * dashboard, a video timeline. Content plays only while that person's job runs (`live`); paused while they
 * think; a lock screen with the real time when they are free. The editor's top line is their real task.
 */

type Rect = [number, number, number, number];
export type ScreenKind = "editor" | "terminal" | "tests" | "social" | "video";

export const SCREEN_KINDS: Record<string, ScreenKind[]> = {
  engineer: ["terminal", "editor", "editor"],
  qa: ["editor", "tests", "terminal"],
  manager: ["social"],
  producer: ["video"],
};

/** The screen that carries the lock-screen clock while its owner is free. */
const MAIN: Record<string, number> = { engineer: 1, qa: 1, manager: 0, producer: 0 };

/** The data-screen names the rest of the office (and its tests) already use. */
const TAG: Record<ScreenKind, string> = { editor: "code", terminal: "terminal", tests: "tests", social: "planner", video: "timeline" };

const cq = (n: number) => `${(n / W) * 100}cqw`;
const TOKENS = ["#c792ea", "#82aaff", "#c3e88d", "#ffcb6b", "#89ddff", "#f78c6c", "#eeffff"];
const LINES = Array.from({ length: 18 }, (_, i) => ({
  indent: [0, 1, 2, 2, 1, 2, 3, 2, 1, 0, 1, 2, 2, 1, 0, 1, 2, 1][i],
  parts: [8 + ((i * 7) % 14), 6 + ((i * 5) % 18), 4 + ((i * 11) % 12)].slice(0, 1 + (i % 3)),
  c: i,
}));

function useClock(on: boolean): string {
  const fmt = () => new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const [t, setT] = useState(fmt);
  useEffect(() => {
    if (!on) return;
    setT(fmt());
    const id = window.setInterval(() => setT(fmt()), 20_000);
    return () => window.clearInterval(id);
  }, [on]);
  return t;
}

function Frame({ r, kind, children, style }: { r: Rect; kind: string; children: ReactNode; style?: CSSProperties }) {
  return (
    <div aria-hidden data-screen={kind} className="pointer-events-none absolute overflow-hidden" style={{ ...box(...r), ...style }}>
      {children}
    </div>
  );
}

function Editor({ task, live }: { task: string; live: boolean }) {
  return (
    <div className="absolute inset-0 bg-[#0b1220]/90 font-mono" style={{ fontSize: cq(2.6), lineHeight: 1.5 }}>
      <div className={`absolute inset-x-0 top-0 ${live ? "fx-ed-scroll" : ""}`} style={{ paddingLeft: "4%", paddingTop: "4%" }}>
        <div className="truncate text-[#6f8faf]" style={{ height: cq(4) }}>{`// ${task || "working"}`}</div>
        {[...LINES, ...LINES].map((l, i) => (
          <div key={i} className="flex items-center gap-[4%]" style={{ height: cq(4), paddingLeft: `${l.indent * 8}%` }}>
            <span className="text-[#3d5470]" style={{ width: "10%" }}>{(i % 18) + 1}</span>
            {l.parts.map((w, j) => (
              <span key={j} className="block rounded-[1px]" style={{ width: `${w}%`, height: "42%", background: TOKENS[(l.c + j * 2) % TOKENS.length], opacity: 0.85 }} />
            ))}
          </div>
        ))}
      </div>
      {live && (
        <div className="absolute inset-x-0 bottom-[6%] flex items-center gap-[3%]" style={{ paddingLeft: "14%", height: cq(4) }}>
          <span className="fx-typeline block h-[42%] rounded-[1px] bg-[#c3e88d]" />
          <span className="fx-caret block h-[70%] w-[3%] bg-[#eaffff]" />
        </div>
      )}
      <div className="absolute inset-x-0 top-0 h-[7%] bg-[#16233a]" />
    </div>
  );
}

function Terminal({ live }: { live: boolean }) {
  return (
    <div className="absolute inset-0 bg-[#05080d]/92" style={{ padding: "8% 10%" }}>
      {Array.from({ length: 9 }, (_, i) => (
        <div key={i} className={`mb-[9%] flex items-center gap-[6%] ${live ? "fx-term-row" : ""}`} style={{ height: cq(2.2), animationDelay: `${i * 0.5}s` }}>
          <span className="block h-full rounded-[1px]" style={{ width: "10%", background: i % 4 === 3 ? "#5cf2c0" : "#7fa6c9" }} />
          <span className="block h-full rounded-[1px] bg-[#9fb3c8]/70" style={{ width: `${30 + ((i * 23) % 50)}%` }} />
        </div>
      ))}
      <span className="fx-caret absolute block bg-[#eaffff]" style={{ left: "10%", bottom: "6%", width: "12%", height: cq(2.4) }} />
    </div>
  );
}

function Tests({ live }: { live: boolean }) {
  return (
    <div className="absolute inset-0 bg-[#07131c]/90" style={{ padding: "7% 8%" }}>
      <div className="mb-[8%] h-[5%] overflow-hidden rounded-full bg-white/10">
        <div className={`h-full rounded-full bg-[#3dff9a] ${live ? "fx-test-bar" : ""}`} style={{ width: live ? undefined : "40%" }} />
      </div>
      {Array.from({ length: 8 }, (_, i) => (
        <div key={i} className="mb-[7%] flex items-center gap-[6%]" style={{ height: cq(2.6) }}>
          <span className={`block aspect-square h-full rounded-full ${live ? "fx-test-dot" : ""}`} style={{ animationDelay: `${i * 0.55}s`, background: live ? undefined : "#3dff9a" }} />
          <span className="block h-[70%] rounded-[1px] bg-[#cfe6f5]/60" style={{ width: `${35 + ((i * 17) % 45)}%` }} />
        </div>
      ))}
    </div>
  );
}

function Social({ live }: { live: boolean }) {
  return (
    <div className="absolute inset-0">
      {/* Only the lower band and the corner: the painted platform icons stay in view. */}
      <div className="absolute inset-x-[8%] bottom-[6%] flex h-[34%] items-end gap-[5%]">
        {[55, 80, 40, 95, 65, 75, 50].map((h, i) => (
          <span key={i} className={`block flex-1 rounded-t-[2px] ${live ? "fx-bar" : ""}`} style={{ height: `${h}%`, background: ["#ff6fc7", "#58d6ff", "#58ff9a", "#ffd36e"][i % 4], opacity: 0.8, animationDelay: `${i * 0.3}s` }} />
        ))}
      </div>
      {live && (
        <>
          <svg viewBox="0 0 100 30" preserveAspectRatio="none" className="absolute inset-x-[8%] bottom-[38%] h-[18%] w-[84%]">
            <path className="fx-chart-line" d="M0 26 L14 20 L28 22 L42 13 L56 16 L70 8 L84 10 L100 2" fill="none" stroke="#7fffd4" strokeWidth="1.6" />
          </svg>
          <div className="fx-toast absolute right-[3%] top-[4%] flex items-center gap-[6%] rounded-[3px] bg-[#0d1a2e]/90 px-[3%]" style={{ height: "16%", width: "34%", border: "1px solid rgba(127,233,255,0.5)" }}>
            <span className="text-[#ff5c9a]" style={{ fontSize: cq(4) }}>❤</span>
            <span className="block h-[30%] flex-1 rounded-[1px] bg-white/60" />
          </div>
        </>
      )}
    </div>
  );
}

function Video({ live }: { live: boolean }) {
  return (
    <div className="absolute inset-0">
      {live && <div className="fx-video-play absolute inset-x-[8%] top-[6%] h-[52%]" style={{ background: "linear-gradient(120deg, rgba(255,200,140,0.25), rgba(120,200,255,0.18), rgba(255,140,200,0.22))" }} />}
      <div className="absolute inset-x-[8%] bottom-[10%] flex h-[16%] items-center gap-[1.5%]">
        {Array.from({ length: 24 }, (_, i) => (
          <span key={i} className={`block flex-1 rounded-[1px] bg-[#7fe9ff] ${live ? "fx-wave" : ""}`} style={{ height: `${30 + ((i * 37) % 70)}%`, opacity: 0.7, animationDelay: `${(i % 6) * 0.12}s` }} />
        ))}
      </div>
      {live && (
        <div className="fx-playhead absolute inset-y-[56%] bottom-[6%] left-0" style={{ width: "200%" }}>
          <div className="absolute inset-y-0" style={{ left: "50%", width: 1.4, background: "#fff", boxShadow: "0 0 4px #fff" }} />
        </div>
      )}
    </div>
  );
}

function Lock({ time }: { time: string }) {
  return (
    <div className="absolute inset-0 flex flex-col items-center justify-center" style={{ background: "radial-gradient(ellipse at 50% 40%, rgba(40,80,140,0.85), rgba(6,14,30,0.92))" }}>
      <span className="font-display font-bold text-white/90" style={{ fontSize: cq(7) }}>{time}</span>
      <span className="mt-[4%] block h-[3%] w-[30%] rounded-full bg-white/30" />
    </div>
  );
}

/**
 * One person's monitors. `live` while their job runs and they are typing; `paused` while they think or
 * write (the screen holds still); `free` shows the lock screen on the main monitor and dims the rest.
 */
export function Screens({ memberKey, rects, task, live, free }: { memberKey: string; rects: Rect[]; task: string; live: boolean; free: boolean }) {
  const kinds = SCREEN_KINDS[memberKey] ?? [];
  const time = useClock(free);
  return (
    <>
      {rects.map((r, i) => {
        const kind = kinds[i] ?? "editor";
        if (free) {
          return i === (MAIN[memberKey] ?? 0) && kind !== "social" && kind !== "video" ? (
            <Frame key={i} r={r} kind="lock"><Lock time={time} /></Frame>
          ) : null;
        }
        const tag = live ? TAG[kind] : "paused";
        return (
          <Frame key={i} r={r} kind={tag}>
            {kind === "editor" && <Editor task={task} live={live} />}
            {kind === "terminal" && <Terminal live={live} />}
            {kind === "tests" && <Tests live={live} />}
            {kind === "social" && <Social live={live} />}
            {kind === "video" && <Video live={live} />}
          </Frame>
        );
      })}
    </>
  );
}

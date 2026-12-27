import { useMemo, useRef } from "react";
import { CABIN, H, MEETING_SCREEN, MEETING_SEAT, PERSON, PLATE, W, box } from "../../pages/office/geometry";
import { useMotion } from "../../lib/motion";
import { GLOW_COLOUR, employeeFx, employeeSpeed } from "../../lib/stateMap";
import type { Glow } from "../../lib/stateMap";
import type { Pose } from "../../lib/office";
import { artOf } from "../../lib/office";
import { OFFICE_BG } from "./bgSpecs";
import { CoreFx } from "./CoreFx";
import type { CoreShape } from "./CoreFx";
import { Trail, showFor, useEasedSpeed, useStage, useTurn, useWorkPhase } from "./TeamLife";
import { Beams, useBeams } from "./Beams";
import { Screens } from "./Screens";
import { Figure, Steam } from "./Figure";
import { OwnerHere } from "./OwnerHere";
import { Elements } from "./Elements";
import type { OwnerState } from "./OwnerHere";
import type { LiveEvent } from "../../lib/types";
import { InLayer, MEMBER_DEPTH } from "./depth";

type Rect = [number, number, number, number];

/** The faces of each member's monitors on the scene art, one rectangle each (scene pixels). */
export const MONITORS: Record<string, Rect[]> = {
  engineer: [[314, 368, 74, 80], [397, 370, 92, 78], [502, 362, 70, 88]],
  qa: [[1108, 366, 95, 102], [1212, 373, 108, 96]],
  manager: [[367, 613, 203, 120]],
  producer: [[1243, 621, 168, 115]],
  growth: [[1252, 106, 84, 54]],
};

/** Zoya's ring light, which glows while she films. */
const RING_LIGHT: Rect = [1118, 605, 80, 80];

const CODE_COLOURS = ["rgba(110,255,170,0.55)", "rgba(110,215,255,0.5)", "rgba(255,200,120,0.45)", "rgba(190,150,255,0.5)"];

/** Rows of code-like bars, the same on every render. */
const CODE_ROWS = Array.from({ length: 24 }, (_, i) => ({ w: 22 + ((i * 37) % 63), indent: (i * 11) % 4, c: CODE_COLOURS[(i * 5) % CODE_COLOURS.length] }));

function CodeScroll({ delay }: { delay: number }) {
  const copy = CODE_ROWS.map((row, i) => (
    <div key={i} className="flex flex-1 items-center" style={{ paddingLeft: `${6 + row.indent * 5}%` }}>
      <div style={{ width: `${row.w}%`, height: "38%", background: row.c, borderRadius: 1 }} />
    </div>
  ));
  return (
    <div className="fx-code absolute inset-x-0 top-0 flex flex-col" style={{ height: "200%", animationDelay: `${-delay}s` }}>
      <div className="flex flex-1 flex-col">{copy}</div>
      <div className="flex flex-1 flex-col">{copy}</div>
    </div>
  );
}

/** One monitor face: a faint flicker and scan band, and scrolling code only while the developer works. */
function MonitorFx({ r, code, busy = code, rest = false, delay }: { r: Rect; code: boolean; busy?: boolean; rest?: boolean; delay: number }) {
  return (
    <div aria-hidden className="pointer-events-none absolute overflow-hidden" style={box(...r)} data-screen={code ? "code" : "idle"}>
      <div className="fx-flicker absolute inset-0" style={{ background: "#9be6ff", animationDelay: `${-delay}s` }} />
      {busy && <div className="fx-scan absolute inset-x-0 top-0" style={{ height: "10%", background: "linear-gradient(transparent, rgba(160,235,255,0.12), transparent)", animationDelay: `${-delay}s` }} />}
      {code && <CodeScroll delay={delay * 1.7} />}
      {rest && <div className="fx-saver absolute inset-0" style={{ background: "rgba(6,20,40,0.42)", animationDelay: `${-delay}s` }} />}
    </div>
  );
}

const PULSE_S: Record<Glow, string> = { bad: "1.6s", warn: "2s", violet: "2.4s", ok: "6s", work: "2.6s" };

function GlowFx({ memberKey, glow }: { memberKey: string; glow: Glow }) {
  const c = GLOW_COLOUR[glow];
  const cabin = CABIN[memberKey];
  const plate = PLATE[memberKey];
  const cls = glow === "ok" ? "fx-success" : "fx-pulse";
  const soft = glow === "work";
  const style = { ["--pulse-s" as string]: PULSE_S[glow], ...(soft ? { opacity: 0.6 } : {}) };
  return (
    <>
      <div aria-hidden data-glow={glow} className={`pointer-events-none absolute rounded-2xl ${cls}`} style={{ ...box(...cabin), ...style, border: `2px solid ${c}${soft ? "99" : ""}`, boxShadow: `inset 0 0 26px ${c}${soft ? "33" : "66"}, 0 0 20px ${c}${soft ? "55" : "99"}` }} />
      {plate && <div aria-hidden className={`pointer-events-none absolute rounded-xl ${cls}`} style={{ ...box(...plate), ...style, border: `1.5px solid ${c}`, boxShadow: `0 0 14px ${c}, inset 0 0 12px ${c}55` }} />}
    </>
  );
}

const centre = (r: Rect): [number, number] => [r[0] + r[2] / 2, r[1] + r[3] / 2];
const SEED: Record<string, number> = { assistant: 5, engineer: 11, qa: 23, manager: 37, producer: 51, growth: 67 };
const PHASE_OFFSET: Record<string, number> = { assistant: 0.6, engineer: 0, qa: 1.3, manager: 2.6, producer: 3.9 };

/**
 * One member's life. At work (a job running or being planned) their screens cycle
 * typing, thinking and writing at their own fast speed; free, the main screen locks. During a meeting their
 * cabin dims, a light trail runs to the lounge and their card appears at the table.
 */
function Person({ memberKey, pose, task = "", away, talking }: { memberKey: string; pose: Pose; task?: string; away: boolean; talking: boolean }) {
  const speedBox = useRef<HTMLDivElement>(null);
  const fx = employeeFx(memberKey, pose);
  const phase = useWorkPhase(fx.working, fx.planning, SEED[memberKey] ?? 7);
  const stage = useStage(away);
  useEasedSpeed(speedBox, employeeSpeed(pose), `${pose}|${phase}|${stage}`);
  const cabin = CABIN[memberKey];
  const person = PERSON[memberKey];
  const seatBox = MEETING_SEAT[memberKey];
  if (!cabin || !person || !seatBox) return null;
  const screens = MONITORS[memberKey] ?? [];
  const typing = fx.working && phase === "typing";
  const show = showFor(stage);
  const delay = `${-(PHASE_OFFSET[memberKey] ?? 0)}s`;
  return (
    <>
      <InLayer at={MEMBER_DEPTH[memberKey] ?? "middle"}>
      <div ref={speedBox} className="pointer-events-none absolute inset-0" data-figure={show.figure ? "desk" : "away"} data-activity={fx.working ? phase : "rest"}>
        {screens.map((r, i) => <MonitorFx key={i} r={r} code={false} busy={fx.screen !== null} rest={pose === "idle"} delay={i * 0.9 + 0.3} />)}
        <Screens memberKey={memberKey} rects={screens} task={task} live={typing} free={!fx.working} />
        {fx.ringLight && (
          <div aria-hidden className="fx-ring-light pointer-events-none absolute rounded-full" style={{ ...box(...RING_LIGHT), background: "radial-gradient(circle, rgba(255,244,205,0.85) 0%, rgba(255,230,170,0.3) 45%, transparent 72%)" }} />
        )}
      </div>
      <Figure memberKey={memberKey} busy={fx.working && phase !== "thinking"} talking={talking} />
      {!fx.working && <Steam memberKey={memberKey} />}
      {/* The cabin dims while its member is at the meeting table. */}
      <div aria-hidden data-fx="away-dim" data-away={show.patch ? "yes" : "no"} className="pointer-events-none absolute rounded-2xl" style={{ ...box(...cabin), background: "rgba(2,8,20,0.42)", opacity: show.patch ? 1 : 0, transition: "opacity 0.6s ease" }} />
      {fx.glow && <GlowFx key={`${memberKey}-${pose}`} memberKey={memberKey} glow={fx.glow} />}
      </InLayer>
      <InLayer at="top">
        {show.trail && <Trail key={show.trail} from={centre(person)} to={centre(seatBox)} reverse={show.trail === "back"} />}
      </InLayer>
      <InLayer at="floor">
      <div className="pointer-events-none absolute" style={{ ...box(...seatBox), opacity: show.seated ? 1 : 0, transition: "opacity 0.6s ease" }} data-fx={show.seated ? "seated" : "seat-empty"}>
        {talking && <span aria-hidden data-fx="turn" className="fx-turn absolute inset-x-[-12%] bottom-[-6%] h-[26%] rounded-full" style={{ background: "radial-gradient(ellipse, rgba(120,230,255,0.85), rgba(0,160,255,0) 70%)" }} />}
        <div className={`absolute inset-0 overflow-hidden rounded-full border-2 bg-[#0b1a30] ${talking ? "fx-talk border-white" : "fx-nod border-[#8ff3ff]"}`} style={{ animationDelay: delay, boxShadow: "0 0 12px 2px rgba(0,200,255,0.75)" }}>
          <img alt="" draggable={false} src={artOf("office", memberKey)} className="h-full w-full object-cover" />
        </div>
      </div>
      </InLayer>
    </>
  );
}

/** The office core's own geometry on the scene art (scene pixels): the globe with the helmet in the centre. */
const CORE: CoreShape = {
  vw: W,
  vh: H,
  glow: { cx: 840, cy: 425, r: 205 },
  globe: { cx: 840, cy: 435, r: 166, hole: { cx: 842, cy: 428, r: 92 } },
  rings: [
    { cx: 840, cy: 435, rx: 170, ry: 170, seconds: 26, colour: "#7fe9ff", w: 2.6 },
    { cx: 845, cy: 632, rx: 146, ry: 11, seconds: 14, colour: "#8cf0ff", w: 2 },
    { cx: 845, cy: 664, rx: 178, ry: 15, seconds: -20, colour: "#d6f6ff", w: 2.2 },
    { cx: 845, cy: 686, rx: 196, ry: 18, seconds: 28, colour: "#59d3ff", w: 2.4 },
    // The ceiling ring: one bright arc travelling round the warm ring.
    { cx: 851, cy: 48, rx: 108, ry: 17, seconds: 6, colour: "#fff1d6", w: 2.6, dash: [9, 91] },
  ],
  core: { cx: 842, cy: 430, r: 152 },
  eyes: [{ x: 807, y: 437, r: 22 }, { x: 876, y: 437, r: 22 }],
  wave: { cx: 840, cy: 435, r: 184, amp: 7 },
  beam: { x: 845, y0: 630, y1: 440, spread: 72 },
  // The small holographic screens either side of the sphere.
  panels: [[630, 422, 41, 75], [662, 532, 29, 68], [1007, 422, 45, 75], [986, 532, 30, 68]],
  orbit: { cx: 840, cy: 435, r: 172 },
  arcRx: 190,
  bg: OFFICE_BG,
  motes: { count: 0, seed: 5 }, // none here: they drifted over people's faces
  dpr: 1,
};

export interface MeetingView {
  attendees: string[];
  topic: string;
}

/**
 * The Virtual Office's life over its picture: the people, screens, pulses, the core and the meeting. Each
 * member's light, screens and hands follow their real pose, and nobody works unless a job is running. While
 * a real meeting is on, its attendees' cards sit round the lounge table.
 */
export function OfficeFx({ members, door, meeting = null, signal = null, owner = null, paused = false }: { members: { key: string; pose: Pose; task?: string }[]; door: { key: string; n: number }; meeting?: MeetingView | null; signal?: LiveEvent | null; owner?: { state: OwnerState; name: string } | null; paused?: boolean }) {
  const on = useMotion();
  const people = useMemo(() => members, [members]);
  const order = meeting?.attendees ?? [];
  const here = order.filter((k) => people.some((m) => m.key === k));
  const turn = useTurn(Boolean(meeting), here);
  const beams = useBeams(signal);
  if (!on) {
    // The voice colour only, and everybody sitting still.
    return (
      <>
        <InLayer at="core"><CoreFx shape={CORE} /></InLayer>
        {["owner", ...people.map((m) => m.key)].map((k) => <InLayer key={k} at={MEMBER_DEPTH[k] ?? "upper"}><Figure memberKey={k} still /></InLayer>)}
      </>
    );
  }
  const doorBox = door.key ? CABIN[door.key] : null;
  return (
    <div aria-hidden data-fx="office" className="pointer-events-none absolute inset-0">
      <InLayer at="upper">
        <Figure memberKey="owner" busy={owner?.state === "desk"} />
        <Steam memberKey="owner" />
      </InLayer>
      <InLayer at="floor">
      {meeting && (
        <div data-fx="meeting-screen" className="absolute flex items-center justify-center overflow-hidden rounded-[0.6em] border border-cyan/50 text-center font-display font-bold leading-tight text-[#bff4ff]" style={{ ...box(...MEETING_SCREEN), background: "rgba(8,24,48,0.88)", fontSize: `${(12 / W) * 100}cqw`, boxShadow: "inset 0 0 8px rgba(0,191,255,0.5)" }}>
          <span className="px-[3%]">{meeting.topic || "Team meeting"}</span>
        </div>
      )}
      </InLayer>
      <InLayer at="top">
        <SceneSweep />
      </InLayer>
      <Elements owner={owner?.state ?? null} signal={signal} busy={people.some((m) => m.pose === "working" || m.pose === "thinking" || m.pose === "reviewing")} meeting={Boolean(meeting)} paused={paused} />
      <InLayer at="core">
        <CoreFx shape={CORE} />
      </InLayer>
      {people.map((m) => <Person key={m.key} memberKey={m.key} pose={m.pose} task={m.task ?? ""} away={here.includes(m.key)} talking={turn === m.key} />)}
      <InLayer at="top">
        <Beams beams={beams} />
      </InLayer>
      {owner && !(meeting && owner.state === "break") && <OwnerHere state={owner.state} name={owner.name} />}
      {doorBox && (
        <InLayer at={MEMBER_DEPTH[door.key] ?? "middle"}>
        <div key={door.n} className="fx-door pointer-events-none absolute rounded-2xl" style={{ ...box(...doorBox), border: "2px solid #19d3ff", boxShadow: "0 0 26px rgba(0,191,255,0.85), inset 0 0 22px rgba(0,191,255,0.35)" }} />
        </InLayer>
      )}
    </div>
  );
}

/** An occasional slow band of light across the whole scene (it lights the plants without moving them). */
function SceneSweep() {
  return (
    <div className="absolute inset-0 overflow-hidden">
      <div className="fx-sweep absolute inset-y-0 left-0 w-[45%]" style={{ animationDuration: "15s", background: "linear-gradient(100deg, transparent 38%, rgba(190,255,200,0.1) 50%, transparent 62%)" }} />
    </div>
  );
}

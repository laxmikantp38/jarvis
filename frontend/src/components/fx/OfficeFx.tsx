import { useMemo, useRef } from "react";
import type { CSSProperties } from "react";
import { BAR, CABIN, COVER, H, MEETING_SEAT, W, box } from "../../pages/office/geometry";
import { useMotion } from "../../lib/motion";
import { GLOW_COLOUR, employeeFx, employeeSpeed } from "../../lib/stateMap";
import type { Glow } from "../../lib/stateMap";
import type { Pose } from "../../lib/office";
import { OFFICE_BG } from "./bgSpecs";
import { CoreFx } from "./CoreFx";
import type { CoreShape } from "./CoreFx";
import { Trail, showFor, useEasedSpeed, useStage, useTurn, useWorkPhase } from "./TeamLife";
import { Beams, useBeams } from "./Beams";
import { Screens } from "./Screens";
import { OwnerHere } from "./OwnerHere";
import { Elements } from "./Elements";
import { Clips, hasClip } from "./Clips";
import type { ClipActivity } from "./Clips";
import type { OwnerState } from "./OwnerHere";
import type { LiveEvent } from "../../lib/types";
import { Coffee, FaceGlow, Notepad, Notes, Phone, SPOTS, Thought, useFreeActivity } from "./Props";

type Rect = [number, number, number, number];

const SCENE = "/assets/studio/design/office-scene.webp";
const FEATHER = "radial-gradient(ellipse closest-side, #000 72%, transparent 100%)";
/** The whole seated person: solid almost to the edge, so the clean chair beneath only shows where they lean away. */
const FIGURE = "radial-gradient(ellipse closest-side, #000 86%, transparent 100%)";

/** The whole-body posture for what someone is doing; it plays at their own speed. */
export function postureFor(doing: string | null): string {
  switch (doing) {
    case "typing": return "fx-pose-type";
    case "thinking": return "fx-pose-think";
    case "writing": return "fx-pose-write";
    case "phone": return "fx-pose-phone";
    case "coffee": return "fx-pose-sip";
    case "music": return "fx-pose-groove";
    default: return "fx-pose-rest";
  }
}

/**
 * A crop of the scene art at the same pixels it came from, so at rest it lies exactly on the painted
 * person. It carries a small transform; the painted pixels underneath never move.
 */
function Sprite({ r, className = "", style, mask = FEATHER }: { r: Rect; className?: string; style?: CSSProperties; mask?: string }) {
  const [x, y, w, h] = r;
  return (
    <div
      aria-hidden
      className={`pointer-events-none absolute ${className}`}
      style={{
        ...box(x, y, w, h),
        backgroundImage: `url(${SCENE})`,
        backgroundSize: `${(W / w) * 100}% ${(H / h) * 100}%`,
        backgroundPosition: `${(x / (W - w)) * 100}% ${(y / (H - h)) * 100}%`,
        backgroundRepeat: "no-repeat",
        WebkitMaskImage: mask,
        maskImage: mask,
        ...style,
      }}
    />
  );
}

/** Where each person and their screens sit on the scene art (scene pixels), measured on the picture. */
interface Seat {
  body: Rect;
  head: Rect;
  hands: Rect;
  /** The faces of the monitors, one rectangle each. */
  screens: Rect[];
  /** The part of a screen that shows work in progress (test results, planner charts, timeline). */
  focus?: Rect;
  /** Where the thinking dots float, above the head. */
  spark: [number, number];
}

export const SEATS: Record<string, Seat> = {
  engineer: { body: [150, 296, 112, 102], head: [190, 300, 48, 52], hands: [228, 376, 70, 24], screens: [[253, 312, 25, 58], [280, 310, 43, 62], [326, 307, 52, 65]], spark: [214, 297] },
  qa: { body: [880, 298, 95, 98], head: [892, 296, 46, 50], hands: [868, 380, 70, 22], screens: [[752, 308, 53, 64], [808, 312, 57, 63], [867, 322, 16, 50]], focus: [808, 312, 57, 63], spark: [915, 293] },
  manager: { body: [180, 520, 100, 108], head: [200, 516, 46, 50], hands: [236, 604, 70, 24], screens: [[259, 533, 118, 63]], focus: [270, 573, 98, 25], spark: [223, 513] },
  producer: { body: [915, 520, 90, 105], head: [930, 522, 46, 50], hands: [905, 606, 60, 24], screens: [[832, 540, 90, 59]], focus: [846, 577, 71, 11], spark: [953, 519] },
};

/** The meeting room's wall screen: lit, but nobody is working on it, so it only flickers. */
const MEETING_SCREEN: Rect = [909, 114, 82, 50];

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
  const bar = BAR[memberKey];
  const cls = glow === "ok" ? "fx-success" : "fx-pulse";
  const soft = glow === "work";
  const style = { ["--pulse-s" as string]: PULSE_S[glow], ...(soft ? { opacity: 0.6 } : {}) };
  return (
    <>
      <div aria-hidden data-glow={glow} className={`pointer-events-none absolute rounded-2xl ${cls}`} style={{ ...box(...cabin), ...style, border: `2px solid ${c}${soft ? "99" : ""}`, boxShadow: `inset 0 0 26px ${c}${soft ? "33" : "66"}, 0 0 20px ${c}${soft ? "55" : "99"}` }} />
      <div aria-hidden className={`pointer-events-none absolute origin-top-left rounded-xl ${cls}`} style={{ ...box(bar.x, bar.y, bar.w, bar.h), ...style, transform: `rotate(${bar.deg}deg)`, border: `1.5px solid ${c}`, boxShadow: `0 0 14px ${c}, inset 0 0 12px ${c}55` }} />
    </>
  );
}

const centre = (r: Rect): [number, number] => [r[0] + r[2] / 2, r[1] + r[3] / 2];
const SEED: Record<string, number> = { engineer: 11, qa: 23, manager: 37, producer: 51 };
const PHASE_OFFSET: Record<string, number> = { engineer: 0, qa: 1.3, manager: 2.6, producer: 3.9 };
const HEADPHONES = new Set(["engineer", "qa", "producer"]);

/**
 * One person. At work (a job running or being planned) they cycle typing, thinking and writing notes at their
 * own fast speed; when free they scroll their phone, sip coffee, listen to music or look around, calmly. During a meeting the figure leaves the cabin (an empty
 * chair is left), travels as a light trail and sits at the table.
 */
function Person({ memberKey, pose, task = "", away, talking }: { memberKey: string; pose: Pose; task?: string; away: boolean; talking: boolean }) {
  const seat = SEATS[memberKey];
  const speedBox = useRef<HTMLDivElement>(null);
  const fx = employeeFx(memberKey, pose);
  const phase = useWorkPhase(fx.working, fx.planning, SEED[memberKey] ?? 7);
  const stage = useStage(away);
  const spots = SPOTS[memberKey];
  const free = useFreeActivity(fx.resting && pose !== "error" && stage === "desk", HEADPHONES.has(memberKey), SEED[memberKey] ?? 7);
  useEasedSpeed(speedBox, employeeSpeed(pose), `${pose}|${phase}|${stage}|${free}`);
  if (!seat) return null;
  const typing = fx.working && phase === "typing";
  const thinking = fx.working && phase === "thinking";
  const writing = fx.working && phase === "writing";
  const show = showFor(stage);
  const delay = `${-(PHASE_OFFSET[memberKey] ?? 0)}s`;
  const seatBox = MEETING_SEAT[memberKey];
  const face = { ["--face" as string]: String(spots?.face ?? 1) } as CSSProperties;
  const head = thinking ? "fx-head-up" : writing || free === "phone" ? "fx-head-down" : typing ? (fx.headTurn ? "fx-head-turn" : "fx-head-work") : "fx-rest-head";
  const body = fx.working ? "fx-body-work" : free === "coffee" || free === "music" ? "fx-lean-back" : "fx-rest-body";
  const posture = postureFor(fx.working ? phase : free);
  // A real video loop of this person, when one was made for what they are doing; it replaces the cut-out figure and props.
  const clipActivity: ClipActivity = fx.working ? (thinking ? "thinking" : "working") : "free";
  const filmed = hasClip(memberKey, clipActivity) && show.figure;
  const cover = COVER[memberKey];
  // The chair base: the whole figure leans, swivels and stretches about it.
  const pivot = `${((cover[0] + cover[2] / 2) / W) * 100}% ${((cover[1] + cover[3]) / H) * 100}%`;
  return (
    <>
      {/* The clean chair under the figure, so a moving figure never shows the painted copy behind it; alone while the figure is away. */}
      <img
        aria-hidden
        alt=""
        src={`/assets/studio/design/empty-${memberKey}.webp`}
        data-fx="empty-chair"
        data-away={show.patch ? "yes" : "no"}
        className="pointer-events-none absolute"
        style={box(...cover)}
        draggable={false}
      />
      <div ref={speedBox} className="pointer-events-none absolute inset-0">
        {seat.screens.map((r, i) => <MonitorFx key={i} r={r} code={false} busy={fx.screen !== null} rest={pose === "idle"} delay={i * 0.9 + 0.3} />)}
        <Clips memberKey={memberKey} activity={clipActivity} show={show.figure} />
        <Screens memberKey={memberKey} rects={seat.screens} task={task} live={typing} free={!fx.working} />
        {fx.ringLight && (
          <div aria-hidden className="fx-ring-light pointer-events-none absolute rounded-full" style={{ ...box(756, 511, 52, 52), background: "radial-gradient(circle, rgba(255,244,205,0.85) 0%, rgba(255,230,170,0.3) 45%, transparent 72%)" }} />
        )}
        <div className="absolute inset-0" style={{ opacity: show.figure ? 1 : 0, transition: "opacity 0.6s ease" }} data-figure={show.figure ? "desk" : "away"} data-activity={free ?? phase}>
          {!filmed && <div key={posture} className={`absolute inset-0 ${posture}`} data-posture={posture} style={{ transformOrigin: pivot, animationDelay: delay, ...face }}>
            <Sprite r={cover} mask={FIGURE} />
            <Sprite r={seat.body} className={body} style={{ animationDelay: delay, ...face }} />
            <Sprite r={seat.head} className={head} style={{ animationDelay: delay, ...face }} />
            {typing && fx.typing && <Sprite r={seat.hands} className="fx-hands" />}
            {spots && free === "phone" && (
              <>
                <FaceGlow at={centre(seat.head)} />
                <Phone key="phone" s={spots} />
              </>
            )}
            {spots && free === "coffee" && <Coffee key="coffee" s={spots} />}
          </div>}
          {spots && thinking && <Thought key="think" at={seat.spark} face={spots.face} />}
          {spots && writing && !filmed && <Notepad key="write" s={spots} />}
          {spots && free === "music" && spots.ear && !filmed && <Notes key="music" at={spots.ear} face={spots.face} />}
        </div>
      </div>
      {fx.glow && <GlowFx key={`${memberKey}-${pose}`} memberKey={memberKey} glow={fx.glow} />}
      {show.trail && <Trail key={show.trail} from={centre(COVER[memberKey])} to={centre(seatBox)} reverse={show.trail === "back"} />}
      <div className="pointer-events-none absolute" style={{ ...box(...seatBox), opacity: show.seated ? 1 : 0, transition: "opacity 0.6s ease" }} data-fx={show.seated ? "seated" : "seat-empty"}>
        {talking && <span aria-hidden data-fx="turn" className="fx-turn absolute inset-x-[-12%] bottom-[-6%] h-[26%] rounded-full" style={{ background: "radial-gradient(ellipse, rgba(120,230,255,0.85), rgba(0,160,255,0) 70%)" }} />}
        <img alt="" aria-hidden draggable={false} src={`/assets/studio/design/meet-${memberKey}.webp`} className={`absolute inset-0 h-full w-full ${talking ? "fx-talk" : "fx-nod"}`} style={{ animationDelay: delay }} />
      </div>
    </>
  );
}

/** The office core's own geometry on the scene art (scene pixels). */
const CORE: CoreShape = {
  vw: W,
  vh: H,
  glow: { cx: 565, cy: 310, r: 135 },
  globe: { cx: 565, cy: 346, r: 120, hole: { cx: 564, cy: 306, r: 66 } },
  rings: [
    { cx: 565, cy: 346, rx: 124, ry: 124, seconds: 26, colour: "#7fe9ff", w: 2.2 },
    { cx: 565, cy: 491, rx: 108, ry: 9, seconds: 14, colour: "#8cf0ff", w: 1.6 },
    { cx: 565, cy: 518, rx: 130, ry: 12, seconds: -20, colour: "#d6f6ff", w: 1.8 },
    { cx: 565, cy: 532, rx: 142, ry: 15, seconds: 28, colour: "#59d3ff", w: 2 },
    // The ceiling ring: one bright arc travelling round the warm ring.
    { cx: 583, cy: 63, rx: 77, ry: 12, seconds: 6, colour: "#fff1d6", w: 2.2, dash: [9, 91] },
  ],
  core: { cx: 564, cy: 318, r: 110 },
  eyes: [{ x: 541, y: 329, r: 17 }, { x: 585, y: 329, r: 17 }],
  wave: { cx: 565, cy: 346, r: 134, amp: 5 },
  beam: { x: 565, y0: 490, y1: 345, spread: 50 },
  // The small holographic screens either side of the sphere.
  panels: [[402, 325, 36, 57], [430, 412, 23, 58], [697, 325, 38, 57], [670, 415, 27, 55]],
  orbit: { cx: 565, cy: 346, r: 124 },
  arcRx: 125,
  bg: OFFICE_BG,
  motes: { count: 34, seed: 5 },
  dpr: 1,
};

export interface MeetingView {
  attendees: string[];
  topic: string;
}

/**
 * The Virtual Office's animation over its picture: sprites cut from the same art, screens, pulses and the
 * core. Each person's motion comes from their real pose; nobody works unless a job is running. While a real
 * meeting is on, its attendees leave their cabins and sit at the meeting-room table.
 */
export function OfficeFx({ members, door, meeting = null, signal = null, owner = null, paused = false }: { members: { key: string; pose: Pose; task?: string }[]; door: { key: string; n: number }; meeting?: MeetingView | null; signal?: LiveEvent | null; owner?: { state: OwnerState; name: string } | null; paused?: boolean }) {
  const on = useMotion();
  const people = useMemo(() => members, [members]);
  const order = meeting?.attendees ?? [];
  const here = order.filter((k) => people.some((m) => m.key === k));
  const turn = useTurn(Boolean(meeting), here);
  const beams = useBeams(signal);
  if (!on) return <CoreFx shape={CORE} />; // the voice colour only, no motion
  const doorBox = door.key ? CABIN[door.key] : null;
  return (
    <div aria-hidden data-fx="office" className="pointer-events-none absolute inset-0">
      <MonitorFx r={MEETING_SCREEN} code={false} delay={0.6} />
      {meeting && (
        <div data-fx="meeting-screen" className="absolute flex items-center justify-center overflow-hidden text-center font-display font-bold leading-tight text-[#bff4ff]" style={{ ...box(...MEETING_SCREEN), background: "rgba(8,24,48,0.93)", fontSize: `${(5.4 / W) * 100}cqw`, boxShadow: "inset 0 0 8px rgba(0,191,255,0.5)" }}>
          <span className="px-[3%]">{meeting.topic || "Team meeting"}</span>
        </div>
      )}
      <SceneSweep />
      <Elements owner={owner?.state ?? null} signal={signal} busy={people.some((m) => m.pose === "working" || m.pose === "thinking")} meeting={Boolean(meeting)} paused={paused} />
      <CoreFx shape={CORE} />
      {people.map((m) => <Person key={m.key} memberKey={m.key} pose={m.pose} task={m.task ?? ""} away={here.includes(m.key)} talking={turn === m.key} />)}
      <Beams beams={beams} />
      {owner && <OwnerHere state={owner.state} name={owner.name} />}
      {doorBox && (
        <div key={door.n} className="fx-door pointer-events-none absolute rounded-2xl" style={{ ...box(...doorBox), border: "2px solid #19d3ff", boxShadow: "0 0 26px rgba(0,191,255,0.85), inset 0 0 22px rgba(0,191,255,0.35)" }} />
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

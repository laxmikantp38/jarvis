import { useEffect, useState } from "react";
import { Shimmer } from "../../components/fx/Shimmer";
import { OfficeFx } from "../../components/fx/OfficeFx";
import { useMotion } from "../../lib/motion";
import { POSE_LABEL, statusWord } from "../../lib/office";
import type { OfficeMember } from "./data";
import { Desk } from "./Desk";
import { Plates } from "./Plates";
// The scene art is the design's own picture, 1102 x 815 design pixels; everything that changes is live text laid over it.
import { BAR, CABIN, ROOM, ROOM_CHIP, H, W, box, pct } from "./geometry";
import type { Meeting } from "./meeting";
import type { LiveEvent } from "../../lib/types";
import type { OwnerState } from "../../components/fx/OwnerHere";

/** The part of the picture that must stay in view: every cabin bar, the name and the cabins (scene pixels). */
const SEE = { x0: 40, x1: 1062, y0: 12, y1: 700 };

function StatusBar({ m }: { m: OfficeMember }) {
  const b = BAR[m.key];
  if (!b) return null;
  const { word, colour } = statusWord(m.key, m.pose);
  const e = (n: number) => `${n / 10.5}em`;
  return (
    <div
      aria-hidden
      className="pointer-events-none absolute origin-top-left text-white"
      style={{ ...box(b.x, b.y, b.w, b.h), transform: `rotate(${b.deg}deg)`, fontSize: `${(10.5 / W) * 100}cqw` }}
    >
      <span
        className="absolute flex items-center gap-[0.5em] rounded-[0.8em] font-extrabold tracking-wide text-white"
        style={{ left: e(8), top: e(13), width: e(80), height: e(20), background: `linear-gradient(180deg, ${colour}88, ${colour}44)`, border: `1px solid ${colour}66`, padding: `0 ${e(4)}`, fontSize: e(10.5) }}
      >
        <span className="h-[0.85em] w-[0.85em] shrink-0 rounded-full" style={{ background: colour, boxShadow: `0 0 6px ${colour}` }} />
        {word}
      </span>
      <span className="absolute line-clamp-2 leading-[1.25]" style={{ left: e(103), top: e(8), width: e(120), fontSize: e(10.5) }}>
        {m.task || "Nothing right now"}
      </span>
      {m.progress !== null && (
        <>
          <span className="absolute overflow-hidden rounded-full bg-white/15" style={{ right: e(33), top: e(30), width: e(54), height: e(6) }}>
            <span className="block h-full rounded-full" style={{ width: `${m.progress}%`, background: "linear-gradient(90deg,#19d3ff,#7ff0ff)", boxShadow: "0 0 8px #19d3ff" }} />
          </span>
          <span className="absolute text-right font-bold" style={{ right: e(8), top: e(11), fontSize: e(11.5) }}>{m.progress}%</span>
        </>
      )}
    </div>
  );
}

/** The office as the design's picture, with live status bars, the live name and a hit area per cabin. */
export function Picture({ members, name, picked, onPick, room, nonce = 0, meeting = null, signal = null, owner = null, paused = false }: {
  members: OfficeMember[]; name: string; picked: string; onPick: (key: string) => void; room: "owner" | "meeting" | ""; nonce?: number; meeting?: Meeting | null; signal?: LiveEvent | null; owner?: { state: OwnerState; name: string } | null; paused?: boolean;
}) {
  const motion = useMotion();
  const [lit, setLit] = useState(room);
  const [door, setDoor] = useState({ key: "", n: 0 });
  useEffect(() => {
    setLit(room);
    if (!room) return;
    const t = window.setTimeout(() => setLit(""), 2600);
    return () => window.clearTimeout(t);
  }, [room, nonce]);
  return (
    <div className="relative aspect-[1102/815] w-full overflow-hidden bg-[#050e1c] [container-type:size] lg:aspect-auto lg:h-full">
      {/* The art is scaled as large as keeps every cabin bar in view, then centred; a wider box is filled by mirroring the art's own edges. */}
      <div
        className="absolute"
        style={{
          ["--ww" as string]: `max(min(calc(100cqh * ${W / (SEE.y1 - SEE.y0)}), calc(100cqw * ${W / (SEE.x1 - SEE.x0)})), calc(100cqh * ${W / H}))`,
          width: "var(--ww)",
          aspectRatio: `${W} / ${H}`,
          left: "calc((100cqw - var(--ww)) / 2)",
          top: `max(calc(100cqh - var(--ww) * ${H / W}), calc(var(--ww) * ${-SEE.y0 / W}))`,
          containerType: "inline-size",
        }}
        data-testid="office-picture"
      >
      <img aria-hidden src="/assets/studio/design/office-edge-l.webp" alt="" className="pointer-events-none absolute right-full top-0 h-full" style={{ width: pct(130, W) }} draggable={false} />
      <img aria-hidden src="/assets/studio/design/office-edge-r.webp" alt="" className="pointer-events-none absolute left-full top-0 h-full" style={{ width: pct(130, W) }} draggable={false} />
      <img src="/assets/studio/design/office-scene.webp" alt="The virtual office" className="absolute inset-0 h-full w-full" draggable={false} />
      <OfficeFx members={members} door={door} signal={signal} owner={owner} paused={paused} meeting={meeting ? { attendees: meeting.attendees, topic: meeting.topic } : null} />
      <Plates />
      {meeting && (
        <span
          data-testid="meeting-chip"
          className="pointer-events-none absolute flex items-center justify-center gap-[3%] rounded-full border border-cyan/70 bg-[#06223d]/90 font-semibold text-[#bff4ff]"
          style={{ ...box(...ROOM_CHIP), fontSize: `${(7.4 / W) * 100}cqw` }}
        >
          <span className="h-[0.6em] w-[0.6em] rounded-full bg-[#19d3ff] shadow-[0_0_6px_#19d3ff]" />
          Meeting in progress
        </span>
      )}
      {members.map((m) => <StatusBar key={m.key} m={m} />)}
      {members.map((m) => <Desk key={`desk-${m.key}`} m={m} />)}
      <h2
        className="pointer-events-none absolute text-center font-display font-extrabold leading-none text-white [text-shadow:0_0_18px_rgba(0,191,255,0.95),0_0_4px_rgba(255,255,255,0.6)]"
        style={{ ...box(480, 388, 168, 40), fontSize: `${(37 / W) * 100}cqw`, letterSpacing: "0.01em" }}
        data-testid="label-core"
      >
        {name.toUpperCase()}
      </h2>
      <Shimmer
        className="absolute text-center font-display font-extrabold leading-none"
        style={{ ...box(480, 388, 168, 40), fontSize: `${(37 / W) * 100}cqw`, letterSpacing: "0.01em" }}
        text={name.toUpperCase()}
      />
      {members.map((m) => {
        const c = CABIN[m.key];
        if (!c) return null;
        return (
          <button
            key={m.key}
            type="button"
            onClick={() => { setDoor((d) => ({ key: m.key, n: d.n + 1 })); onPick(m.key); }}
            aria-pressed={picked === m.key}
            aria-label={`${m.name}, ${m.title}, ${POSE_LABEL[m.pose]}`}
            className="absolute rounded-2xl focus-visible:outline focus-visible:outline-2 focus-visible:outline-cyan"
            style={{ ...box(...c), boxShadow: picked === m.key ? "0 0 0 2px rgba(0,191,255,0.9), 0 0 24px rgba(0,191,255,0.6)" : undefined }}
          />
        );
      })}
      {lit && (
        <span
          aria-hidden
          className={`pointer-events-none absolute rounded-2xl border-2 border-cyan shadow-[0_0_28px_rgba(0,191,255,0.9),inset_0_0_24px_rgba(0,191,255,0.35)] ${motion ? "fx-room" : ""}`}
          style={box(...ROOM[lit])}
        />
      )}
      </div>
    </div>
  );
}

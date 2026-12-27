import { useEffect, useMemo, useRef, useState } from "react";
import { DEPTHS, DEPTH_Z, InLayer, LayersProvider, MEMBER_DEPTH } from "../../components/fx/depth";
import type { ReactNode } from "react";
import type { Depth, LayerNodes } from "../../components/fx/depth";
import { Shimmer } from "../../components/fx/Shimmer";
import { OfficeFx } from "../../components/fx/OfficeFx";
import { useMotion } from "../../lib/motion";
import { POSE_LABEL } from "../../lib/office";
import type { OfficeMember } from "./data";
import { Plate, OwnerSign } from "./Plates";
// The scene art is the owner's picture, 1672 x 941; everything that changes is live text laid over it.
import { CABIN, ROOM, ROOM_CHIP, SCENE_ART, H, W, box, pct } from "./geometry";
import type { Meeting } from "./meeting";
import type { LiveEvent } from "../../lib/types";
import type { OwnerState } from "../../components/fx/OwnerHere";
import { useTilt } from "./tilt";

/** The part of the picture that must stay in view: every cabin, its plate and the rooms (scene pixels). */
const SEE = { x0: 20, x1: 1652, y0: 0, y1: 900 };
/** The mirrored strips that fill a box wider than the picture (scene pixels wide). */
const EDGE = 200;
/** The stage's perspective, in percent of the scene's width; each layer is scaled so it sits on the art at rest. */
const PERSPECTIVE = 140;
/** The cut-out art of each depth layer (the back layer is the whole picture). */
const LAYER_ART: Partial<Record<Depth, string>> = Object.fromEntries(
  (["upper", "core", "middle", "floor", "front", "edge"] as const).map((d) => [d, `/assets/studio/design/office-depth-${d}-v3.webp?v=2`]),
);

/** The assistant's name over the core, under the helmet's chin. */
const CORE_LABEL: [number, number, number, number] = [730, 522, 220, 52];

/** The office as the owner's picture, with live plates, the live name and a hit area per cabin; `children` hang in it (the camera). */
export function Picture({ members, name, picked, onPick, room, nonce = 0, meeting = null, signal = null, owner = null, paused = false, children }: {
  members: OfficeMember[]; name: string; picked: string; onPick: (key: string) => void; room: "owner" | "meeting" | ""; nonce?: number; meeting?: Meeting | null; signal?: LiveEvent | null; owner?: { state: OwnerState; name: string } | null; paused?: boolean; children?: ReactNode;
}) {
  const motion = useMotion();
  const [lit, setLit] = useState(room);
  const [door, setDoor] = useState({ key: "", n: 0 });
  const [nodes, setNodes] = useState<LayerNodes>({});
  const stage = useRef<HTMLDivElement>(null);
  const rig = useRef<HTMLDivElement>(null);
  useTilt(stage, rig, motion);
  // One stable ref callback per layer, so the layer nodes are recorded once.
  const refs = useMemo(
    () => Object.fromEntries(DEPTHS.map((d) => [d, (el: HTMLDivElement | null) => {
      if (el) setNodes((now) => (now[d] === el ? now : { ...now, [d]: el }));
    }])) as Record<Depth, (el: HTMLDivElement | null) => void>,
    [],
  );
  useEffect(() => {
    setLit(room);
    if (!room) return;
    const t = window.setTimeout(() => setLit(""), 2600);
    return () => window.clearTimeout(t);
  }, [room, nonce]);
  return (
    <div className="relative aspect-[1672/941] w-full overflow-clip bg-[#050e1c] [container-type:size] lg:aspect-auto lg:h-full">
      {/* The art is scaled as large as keeps every cabin in view, then centred; a wider box is filled by mirroring the art's own edges. */}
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
        ref={stage}
      >
      {/* The rig itself lets clicks through: its flat plane lies in front of the layers further back. */}
      {/* The 2.5D stage: the art cut into depth layers, each overlay in its own layer, the whole tilting gently. */}
      <div className="absolute inset-0" style={{ perspective: `${PERSPECTIVE}cqw` }}>
        <div ref={rig} data-testid="office-rig" className="office-rig pointer-events-none absolute inset-0">
          {DEPTHS.map((d) => (
            <div key={d} ref={refs[d]} data-depth={d} className="pointer-events-none absolute inset-0 [container-type:inline-size]" style={{ transform: `translateZ(${DEPTH_Z[d]}cqw) scale(${(PERSPECTIVE - DEPTH_Z[d]) / PERSPECTIVE})` }}>
              {d === "back" && (
                <>
                  <img aria-hidden src="/assets/studio/design/office-edge-l-v2.webp" alt="" className="absolute right-full top-0 h-full" style={{ width: pct(EDGE, W) }} draggable={false} />
                  <img aria-hidden src="/assets/studio/design/office-edge-r-v2.webp" alt="" className="absolute left-full top-0 h-full" style={{ width: pct(EDGE, W) }} draggable={false} />
                  <img src={SCENE_ART} alt="The virtual office" className="absolute inset-0 h-full w-full" draggable={false} />
                </>
              )}
              {LAYER_ART[d] && <img aria-hidden src={LAYER_ART[d]} alt="" className="absolute inset-0 h-full w-full" draggable={false} />}
            </div>
          ))}
        </div>
      </div>
      <LayersProvider value={nodes}>
      <OfficeFx members={members} door={door} signal={signal} owner={owner} paused={paused} meeting={meeting ? { attendees: meeting.attendees, topic: meeting.topic } : null} />
      <InLayer at="upper">
      <OwnerSign />
      </InLayer>
      <InLayer at="floor">
      {meeting && (
        <span
          data-testid="meeting-chip"
          className="pointer-events-none absolute flex items-center justify-center gap-[3%] rounded-full border border-cyan/70 bg-[#06223d]/90 font-semibold text-[#bff4ff]"
          style={{ ...box(...ROOM_CHIP), fontSize: `${(11 / W) * 100}cqw` }}
        >
          <span className="h-[0.6em] w-[0.6em] rounded-full bg-[#19d3ff] shadow-[0_0_6px_#19d3ff]" />
          Meeting in progress
        </span>
      )}
      </InLayer>
      <InLayer at="upper">
      {lit && (
        <span
          aria-hidden
          className={`pointer-events-none absolute rounded-2xl border-2 border-cyan shadow-[0_0_28px_rgba(0,191,255,0.9),inset_0_0_24px_rgba(0,191,255,0.35)] ${motion ? "fx-room" : ""}`}
          style={box(...ROOM[lit])}
        />
      )}
      </InLayer>
      <InLayer at="core">
      <h2
        className="pointer-events-none absolute text-center font-display font-extrabold leading-none text-white [text-shadow:0_0_18px_rgba(0,191,255,0.95),0_0_4px_rgba(255,255,255,0.6)]"
        style={{ ...box(...CORE_LABEL), fontSize: `${(46 / W) * 100}cqw`, letterSpacing: "0.01em" }}
        data-testid="label-core"
      >
        {name.toUpperCase()}
      </h2>
      <Shimmer
        className="absolute text-center font-display font-extrabold leading-none"
        style={{ ...box(...CORE_LABEL), fontSize: `${(46 / W) * 100}cqw`, letterSpacing: "0.01em" }}
        text={name.toUpperCase()}
      />
      </InLayer>
      {children}
      {members.map((m) => {
        const c = CABIN[m.key];
        if (!c) return null;
        return (
          <InLayer key={m.key} at={MEMBER_DEPTH[m.key] ?? "middle"}>
          <Plate m={m} />
          <button
            type="button"
            onClick={() => { setDoor((d) => ({ key: m.key, n: d.n + 1 })); onPick(m.key); }}
            aria-pressed={picked === m.key}
            aria-label={`${m.name}, ${m.title}, ${POSE_LABEL[m.pose]}`}
            className="pointer-events-auto absolute rounded-2xl focus-visible:outline focus-visible:outline-2 focus-visible:outline-cyan"
            style={{ ...box(...c), boxShadow: picked === m.key ? "0 0 0 2px rgba(0,191,255,0.9), 0 0 24px rgba(0,191,255,0.6)" : undefined }}
          />
          </InLayer>
        );
      })}
      </LayersProvider>
      </div>
    </div>
  );
}

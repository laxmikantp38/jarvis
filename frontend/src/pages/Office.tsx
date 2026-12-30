import { useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { useSearchParams } from "react-router-dom";
import { useChrome } from "../app/chrome";
import { Beams, useBeams } from "../components/fx/Beams";
import type { Pt } from "../components/fx/Beams";
import { Figure, artUrl } from "../components/fx/Figure";
import { FrontDesk } from "../components/fx/FrontDesk";
import { Hologram } from "../components/fx/Hologram";
import { DeskLife, RoomBack, RoomFront } from "../components/fx/RoomLife";
import { CloseButton, Modal } from "../components/Modal";
import { useLive } from "../lib/live";
import { useMotion } from "../lib/motion";
import { GLOW_COLOUR, employeeFx } from "../lib/stateMap";
import { useTalking } from "../lib/talking";
import { fetchVoiceLive, useVoiceLive } from "../lib/useHandsFree";
import { NameCard, WallSign } from "./office/Cards";
import type { Seated } from "./office/Cards";
import { CameraPreview, CameraWindow, useOfficeCamera } from "./office/Camera";
import { CloseUp } from "./office/CloseUp";
import { MeetingRoom } from "./office/MeetingRoom";
import { MemberModal } from "./office/MemberModal";
import { Rail } from "./office/Rail";
import type { RailTab } from "./office/Rail";
import { Plates, Printed, Studio } from "./office/Studio";
import { useOffice } from "./office/data";
import { LIFE } from "./office/life";
import { useMeeting } from "./office/meeting";
import { DESIGN_W, OFFICES, OWNER, PEOPLE, at, fit, systemOf } from "./office/seats";
import type { System } from "./office/seats";
import { useTilt } from "./office/tilt";

/** The eighth place in the Mac's wall of cabins: the assistant's own. */
const GLOBE_CABIN = [1554, 543, 475, 391];

/** A window wider than the design: the room fades into its own blurred edge. */
const SIDES = "linear-gradient(90deg, transparent, #000 20px, #000 calc(100% - 20px), transparent)";

/** The page's box, measured. */
function useSize() {
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 1600, height: 842 });
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const read = () => el.clientWidth && el.clientHeight && setSize({ width: el.clientWidth, height: el.clientHeight });
    read();
    const watch = typeof ResizeObserver === "function" ? new ResizeObserver(read) : null; // the frame changes with the window
    watch?.observe(el);
    return () => watch?.disconnect();
  }, []);
  return { box, ...size };
}

/** The middle of somebody's face, where a line of light starts or lands. */
const faceOf = (system: System, key: string): Pt | null => {
  const head = PEOPLE[system][key]?.head;
  return head ? [head[0] + head[2] / 2, head[1] + head[3] / 2] : null;
};

/**
 * The Virtual Office: this kind of computer's own design, drawn at the design's size and scaled to the window,
 * with the team moving in it and everything that changes written live. A click on anybody opens their details.
 */
export function Office() {
  const { overview, members } = useOffice();
  const { connected, lastEvent } = useLive();
  const { meeting, known, busy: meetingBusy, toggle: toggleMeeting } = useMeeting();
  const { box, width, height } = useSize();
  const room = useRef<HTMLDivElement>(null);
  const motion = useMotion();
  useTilt(box, room, motion);
  const beams = useBeams(lastEvent);
  const { setChat } = useChrome();
  const [params, setParams] = useSearchParams();
  const voice = useVoiceLive();
  const talking = useTalking();
  const camera = useOfficeCamera();
  const [selected, setSelected] = useState("");
  const [open, setOpen] = useState<"" | "camera" | "live">("");
  const [cabins, setCabins] = useState(false);
  /** Another page's header leads here: to the meeting, or to the live operations. */
  const asked = params.get("open");
  const [tab, setTab] = useState<RailTab>("overview");

  useEffect(() => {
    if (connected) void fetchVoiceLive(); // the stream came back: whatever passed meanwhile is read again
  }, [connected]);

  useEffect(() => {
    if (!asked || (asked === "meeting" && !known)) return;
    setParams((now) => { now.delete("open"); return now; }, { replace: true });
    if (asked === "live") setOpen("live");
    else if (asked === "meeting" && meeting) setCabins(false);
    else if (asked === "meeting") void toggleMeeting();
  }, [asked, known, meeting, setParams, toggleMeeting]);
  useEffect(() => setCabins(false), [meeting?.id]);

  const system = systemOf(params.get("office") ?? overview?.system);
  const office = OFFICES[system];
  const globe = LIFE[system].globe;
  const { scale, shown } = fit(office, width, height);
  // A taller window than the design: the wall of cabins sits in the middle; the room stays under its ceiling.
  const spare = system === "mac" ? Math.max(0, (height / scale - office.bottom + office.from) / 2) : 0;
  /** A window taller than the Windows design shows the ceiling too. */
  const more = system === "windows" ? Math.min(office.from, Math.max(0, height / scale - (1152 - office.from))) : 0;
  const top = office.from - more;
  /** The Windows room goes on under its desks; the Mac's wall of cabins ends. */
  const end = system === "mac" ? office.bottom : 1152;
  const picked = members.find((m) => m.key === selected) ?? null;
  const paused = talking?.paused === true;

  // Who is speaking: the owner while they are heard, the member while they answer.
  const step = voice.state === "speaking" || voice.phase === "responding" ? "answer" : voice.member && voice.phase === "listening" ? "owner" : "";
  // The voice gives a first name; the seats go by key.
  const speaker = members.find((m) => voice.member !== "" && (m.key === voice.member || m.name.split(" ")[0] === voice.member.split(" ")[0]))?.key;
  /** The two at the front desk face the room, and turn to each other for as long as they talk. */
  const pose = speaker !== "assistant" ? "front" : step === "answer" ? "answer" : "listen";
  const nameOf = (key: string) => members.find((m) => m.key === key)?.name.split(" ")[0] ?? "";
  const speaks = (key: string) => (step === "owner" && key === OWNER) || (step === "answer" && speaker === key);

  const chief: Seated = { key: OWNER, name: overview?.owner || "Owner", title: system === "mac" ? "Founder & CEO" : "CEO & Founder", pose: "idle", task: "", progress: null };
  const seated: Seated[] = [chief, ...members].filter((m) => office.plate[m.key]);

  return (
    <div ref={box} className="relative overflow-hidden" data-testid="office" data-office={system} style={{ height: "calc(100vh - var(--head, 0px) - var(--foot, 0px))", background: system === "mac" ? "#03060f" : "#050b14", "--accent": office.accent } as CSSProperties}>
      <div className="absolute left-0 top-0 origin-top-left" style={{ width: shown, height: height / scale, transform: `scale(${scale})` }}>
        {!overview ? <p className="p-10 text-[22px] text-ink-dim">Loading...</p> : (
          <>
            {system === "windows" && shown > DESIGN_W && <img alt="" draggable={false} src={artUrl(system, "scene")} className="absolute max-w-none blur-[14px] brightness-75" style={{ left: -20, top: -top - 20, width: shown + 40, height: 1192 }} />}
            <div className="absolute" style={{ left: (shown - DESIGN_W) / 2, top: spare - top, width: DESIGN_W, height: end, overflow: "clip", clipPath: `inset(${top}px 0 0 0)`, ...(shown > DESIGN_W ? { maskImage: SIDES, WebkitMaskImage: SIDES } : {}) }}>
              <div className="office-camera absolute inset-0" data-near={system === "windows" && voice.member !== ""} style={{ perspective: system === "mac" ? 6000 : 3000 }}>
                <div ref={room} data-testid="office-room" className="office-room absolute inset-0" style={{ "--over": system === "mac" ? 1 : 1.015 } as CSSProperties}>
                  <img alt="" draggable={false} src={artUrl(system, "scene")} className="absolute left-0 top-0 max-w-none" style={{ width: DESIGN_W, height: 1152 }} />
                  <RoomBack system={system} />
                  {system === "windows" ? <Studio data={overview} office={office} onAssistant={() => setChat(true)} onMeeting={() => { if (meeting) setCabins(false); else void toggleMeeting(); }} /> : <WallSign office={office} system={system} company={overview.company} />}
                  {system === "mac" && <div aria-hidden className="absolute rounded-[18px] border border-[#ff7a2f]/45" style={{ ...at(GLOBE_CABIN), background: "radial-gradient(circle at 50% 45%, #2a1408, #0b0a10 72%)" }} />}
                  {system === "mac" && <Hologram name={overview.name} {...globe} warm onClick={() => setChat(true)} />}
                  {seated.map((m) => <DeskLife key={m.key} system={system} memberKey={m.key} busy={m.pose === "working" && !paused} />)}
                  {seated.map((m) => (PEOPLE[system][m.key]?.calm ? null : <Figure key={m.key} system={system} memberKey={m.key} busy={m.pose === "working"} talking={speaks(m.key)} still={paused && m.key !== OWNER && m.pose === "working"} />))}
                  {system === "windows" && <FrontDesk pose={pose}><Printed company={overview.company} r={[1203, 844, 56, 46]} mark={26} /></FrontDesk>}
                  {system === "mac" && seated.filter((m) => speaks(m.key)).map((m) => <span key={m.key} aria-hidden className="pointer-events-none absolute rounded-[18px] border-[3px]" style={{ ...at(office.cabin[m.key]), borderColor: office.accent, boxShadow: `0 0 26px ${office.accent}` }} />)}
                  <RoomFront paused={paused} />
                  {motion && seated.map((m) => {
                    const glow = employeeFx(m.key, m.pose).glow;
                    if (!glow) return null;
                    const c = glow === "work" ? office.accent : GLOW_COLOUR[glow];
                    return <span key={`${m.key}-${m.pose}`} aria-hidden data-glow={glow} className={`pointer-events-none absolute rounded-[22px] ${glow === "ok" ? "fx-success" : "fx-pulse"}`} style={{ ...at((system === "mac" ? office.cabin : office.plate)[m.key]), "--pulse-s": "2.4s", boxShadow: `0 0 26px 5px ${c}` } as CSSProperties} />;
                  })}
                  {system === "windows" ? <Plates people={seated} speaks={speaks} office={office} inMeeting={meeting?.attendees ?? []} /> : seated.map((m) => <NameCard key={m.key} who={m} system={system} office={office} talking={speaks(m.key)} edge={(DESIGN_W + shown) / 2} state={meeting?.attendees.includes(m.key) ? "In meeting" : undefined} />)}
                  <Beams beams={beams} core={[globe.left + 243 * globe.scale, globe.top + 205 * globe.scale]} owner={faceOf(system, OWNER) ?? [0, 0]} place={(key) => faceOf(system, key)} />
                  {seated.map((m) => (
                    <button key={m.key} type="button" onClick={() => (m.key === OWNER ? setOpen("camera") : setSelected(m.key))} aria-label={m.key === OWNER ? `${m.name}: show the camera` : `Open ${m.name}, ${m.title}`} title={m.task || m.title}
                      className="office-seat absolute rounded-[20px]" style={at(office.cabin[m.key])} />
                  ))}
                </div>
              </div>
              {system === "windows" && <CloseUp on={pose !== "front"} name={nameOf("assistant")} speaking={pose === "answer"} left={96} top={676} />}
              <CameraPreview camera={camera} onOpen={() => setOpen("camera")} left={system === "windows" ? 690 : DESIGN_W / 2} top={top + 8} />
            </div>
          </>
        )}
      </div>

      {meeting && !cabins && overview && (
        <MeetingRoom meeting={meeting} people={seated.filter((m) => m.key === OWNER || meeting.attendees.includes(m.key))} system={system} office={office} data={overview} speaks={speaks}
          busy={meetingBusy} onEnd={() => void toggleMeeting()} onBack={() => setCabins(true)} />
      )}
      {picked && <MemberModal member={picked} onClose={() => setSelected("")} />}
      {open === "camera" && <CameraWindow camera={camera} owner={overview?.owner || "Owner"} now={overview?.now} zone={overview?.zone} onClose={() => setOpen("")} />}
      {open === "live" && overview && (
        <Modal label="Live operations" onClose={() => setOpen("")} className="h-[86vh] w-[460px] overflow-hidden">
          <span className="absolute right-3 top-3 z-10"><CloseButton onClick={() => setOpen("")} /></span>
          <Rail data={overview} members={members} picked={picked} onPick={(key) => { setOpen(""); setSelected(key); }} live={connected} tab={tab} onTab={setTab} inMeeting={meeting?.attendees ?? []} />
        </Modal>
      )}
    </div>
  );
}

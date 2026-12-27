import { useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useChrome } from "../app/chrome";
import { Figure, artUrl } from "../components/fx/Figure";
import { CloseButton, Modal } from "../components/Modal";
import { AGAIN, emergencyStop } from "../components/status/emergency";
import { StatusGroup } from "../components/status/StatusGroup";
import { change } from "../lib/api";
import { useLive } from "../lib/live";
import { fetchTalking, useTalking } from "../lib/talking";
import { fetchVoiceLive, setVoiceMuted, useVoiceLive } from "../lib/useHandsFree";
import { NameCard, WallSign } from "./office/Cards";
import type { Seated } from "./office/Cards";
import { Restarting, useRestart } from "../components/shutdown";
import { CameraPreview, CameraWindow, useOfficeCamera } from "./office/Camera";
import { Controls } from "./office/Controls";
import { Header } from "./office/Header";
import { MeetingRoom } from "./office/MeetingRoom";
import { MemberModal } from "./office/MemberModal";
import { Rail } from "./office/Rail";
import type { RailTab } from "./office/Rail";
import { useOffice } from "./office/data";
import { useMeeting } from "./office/meeting";
import { DESIGN_W, OFFICES, OWNER, at, fit, systemOf } from "./office/seats";

/** The page's box, measured. */
function useSize() {
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 1600, height: 842 });
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const read = () => el.clientWidth && el.clientHeight && setSize({ width: el.clientWidth, height: el.clientHeight });
    read();
    window.addEventListener("resize", read);
    return () => window.removeEventListener("resize", read);
  }, []);
  return { box, ...size };
}

/**
 * The Virtual Office: this kind of computer's own design, drawn at the design's size and scaled to the window,
 * with the team moving in it and everything that changes written live. A click on anybody opens their details.
 */
export function Office() {
  const { overview, members } = useOffice();
  const { connected } = useLive();
  const { meeting, busy: meetingBusy, toggle: toggleMeeting } = useMeeting();
  const { box, width, height } = useSize();
  const { chat, setChat, waiting } = useChrome();
  const [params, setParams] = useSearchParams();
  const go = useNavigate();
  const voice = useVoiceLive();
  const talking = useTalking();
  const camera = useOfficeCamera();
  const [selected, setSelected] = useState("");
  const [open, setOpen] = useState<"" | "camera" | "more" | "live">("");
  const [cabins, setCabins] = useState(false);
  /** Another page's header leads here: to the meeting, or to the live operations. */
  const asked = params.get("open");
  const [tab, setTab] = useState<RailTab>("overview");
  const [busy, setBusy] = useState("");
  const [said, setSaid] = useState("");

  useEffect(() => {
    if (connected) void fetchVoiceLive(); // the stream came back: whatever passed meanwhile is read again
  }, [connected]);

  useEffect(() => {
    if (!asked) return;
    setParams((now) => { now.delete("open"); return now; }, { replace: true });
    if (asked === "live") setOpen("live");
    else if (asked === "meeting" && !meeting) void toggleMeeting();
  }, [asked, meeting, setParams, toggleMeeting]);
  useEffect(() => setCabins(false), [meeting?.id]);

  const system = systemOf(params.get("office") ?? overview?.system);
  const office = OFFICES[system];
  const { scale, shown } = fit(office, width, height);
  // A taller window than the design: the wall of cabins sits in the middle; the room stays under its ceiling.
  const spare = system === "mac" ? Math.max(0, (height / scale - office.bottom) / 2) : 0;
  const picked = members.find((m) => m.key === selected) ?? null;
  const micOff = voice.muted || voice.state === "muted" || voice.state === "off" || !voice.enabled;
  const paused = talking?.paused === true;

  const again = useRestart(overview?.name ?? "");

  const act = async (what: string, run: () => Promise<string>) => {
    setBusy(what);
    setSaid(await run());
    setBusy("");
  };
  const mic = () => act("mic", async () => (!voice.enabled ? "The voice is off." : (await setVoiceMuted(voice.state === "dnd" ? false : !voice.muted)) ? "" : "The voice did not answer."));
  const hand = () => act("hand", async () => {
    const result = await change("POST", "/api/talking", { do: paused ? "resume" : "pause" });
    void fetchTalking();
    return result.ok ? "" : result.message;
  });
  const stop = () => act("stop", async () => {
    const result = await emergencyStop();
    return result.ok ? `${result.message} ${AGAIN}` : result.message;
  });

  // Who is speaking: the owner while they are heard, the member while they answer.
  const step = voice.state === "speaking" || voice.phase === "responding" ? "answer" : voice.member && voice.phase === "listening" ? "owner" : "";
  const speaks = (key: string) => (step === "owner" && key === OWNER) || (step === "answer" && voice.member === key);

  const chief: Seated = { key: OWNER, name: overview?.owner || "Owner", title: "Founder & CEO", pose: "idle", task: "", progress: null };
  const seated: Seated[] = [chief, ...members].filter((m) => office.plate[m.key]);

  return (
    <div ref={box} className="relative h-screen overflow-hidden" data-testid="office" data-office={system} style={{ background: system === "mac" ? "#03060f" : "#050b14", "--accent": office.accent } as CSSProperties}>
      <div className="absolute left-0 top-0 origin-top-left" style={{ width: shown, height: height / scale, transform: `scale(${scale})` }}>
        {!overview ? <p className="p-10 text-[22px] text-ink-dim">Loading...</p> : (
          <>
            <Header office={office} system={system} data={overview} online={overview.online ? members.length + 1 : 0} micOff={micOff} onMic={() => void mic()} onCamera={() => setOpen("camera")} meeting={Boolean(meeting)} onMeeting={() => void toggleMeeting()} onLounge={() => setOpen("live")} onRestart={() => void again.restart()} />
            <div className="absolute" style={{ left: (shown - DESIGN_W) / 2, top: spare, width: DESIGN_W, height: office.bottom, overflow: "clip", clipPath: `inset(${office.header}px 0 0 0)` }}>
              <img alt="" draggable={false} src={artUrl(system, "scene")} className="absolute left-0 top-0 max-w-none" style={{ width: DESIGN_W, height: 1152 }} />
              <WallSign office={office} system={system} company={overview.company} />
              {seated.map((m) => <Figure key={m.key} system={system} memberKey={m.key} busy={m.pose === "working"} talking={speaks(m.key)} still={paused && m.key !== OWNER && m.pose === "working"} />)}
              {system === "mac" && seated.filter((m) => speaks(m.key)).map((m) => <span key={m.key} aria-hidden className="pointer-events-none absolute rounded-[18px] border-[3px]" style={{ ...at(office.cabin[m.key]), borderColor: office.accent, boxShadow: `0 0 26px ${office.accent}` }} />)}
              {seated.map((m) => <NameCard key={m.key} who={m} system={system} office={office} talking={speaks(m.key)} edge={(DESIGN_W + shown) / 2} state={meeting?.attendees.includes(m.key) ? "In meeting" : undefined} />)}
              {seated.map((m) => (
                <button key={m.key} type="button" onClick={() => (m.key === OWNER ? setOpen("camera") : setSelected(m.key))} aria-label={m.key === OWNER ? `${m.name}: show the camera` : `Open ${m.name}, ${m.title}`} title={m.task || m.title}
                  className="office-seat absolute rounded-[20px]" style={at(office.cabin[m.key])} />
              ))}
              {!chat && <Controls office={office} system={system} micOff={micOff} cameraOn={camera.on} paused={paused} waiting={waiting} busy={busy} onMic={() => void mic()} onCamera={() => setOpen("camera")} onScreen={() => go("/desktop")} onHand={() => void hand()} onChat={() => setChat(true)} onMore={() => setOpen("more")} onStop={() => void stop()} />}
              <CameraPreview camera={camera} onOpen={() => setOpen("camera")} left={DESIGN_W / 2} top={office.header + 10} />
              {(said || again.error) && (
                <p role="status" className="absolute left-1/2 z-20 flex max-w-[900px] -translate-x-1/2 items-center gap-4 rounded-2xl border bg-[#0b1a2e] px-5 py-3 text-[20px]" style={{ top: office.bar[1] - 84, borderColor: office.accent }}>
                  {said || again.error}<button type="button" aria-label="Dismiss" onClick={() => { setSaid(""); again.clearError(); }}>×</button>
                </p>
              )}
            </div>
          </>
        )}
      </div>

      {meeting && !cabins && overview && (
        <MeetingRoom meeting={meeting} people={seated.filter((m) => m.key === OWNER || meeting.attendees.includes(m.key))} system={system} office={office} data={overview} speaks={speaks}
          busy={meetingBusy} onEnd={() => void toggleMeeting()} onBack={() => setCabins(true)} />
      )}
      {again.restarting && <Restarting name={overview?.name ?? ""} />}
      {picked && <MemberModal member={picked} onClose={() => setSelected("")} />}
      {open === "camera" && <CameraWindow camera={camera} owner={overview?.owner || "Owner"} now={overview?.now} zone={overview?.zone} onClose={() => setOpen("")} />}
      {open === "live" && overview && (
        <Modal label="Live operations" onClose={() => setOpen("")} className="h-[86vh] w-[460px] overflow-hidden">
          <span className="absolute right-3 top-3 z-10"><CloseButton onClick={() => setOpen("")} /></span>
          <Rail data={overview} members={members} picked={picked} onPick={(key) => { setOpen(""); setSelected(key); }} live={connected} tab={tab} onTab={setTab} inMeeting={meeting?.attendees ?? []} />
        </Modal>
      )}
      {open === "more" && (
        <Modal label="Office controls" onClose={() => setOpen("")} className="w-[620px] p-5">
          <div className="mb-4 flex items-center justify-between"><h2 className="font-display text-lg font-bold">Office controls</h2><CloseButton onClick={() => setOpen("")} /></div>
          <StatusGroup />
          <div className="mt-4 grid grid-cols-2 gap-3 text-sm font-semibold [&>button]:rounded-xl [&>button]:border [&>button]:border-cyan/40 [&>button]:bg-[#0b1a2e] [&>button]:px-4 [&>button]:py-3 [&>button:hover]:bg-cyan/15">
            <button type="button" disabled={meetingBusy} onClick={() => { setOpen(""); void toggleMeeting(); }}>{meeting ? "End meeting" : "Call meeting"}</button>
            {meeting && <button type="button" onClick={() => { setOpen(""); setCabins(false); }}>Open the meeting</button>}
            <button type="button" onClick={() => setOpen("live")}>Live operations</button>
            <button type="button" onClick={() => go("/approvals")}>Waiting for you: {overview?.kpis.approvals ?? 0}</button>
            <button type="button" onClick={() => go("/tasks")}>Active tasks: {overview?.kpis.active ?? 0}</button>
          </div>
        </Modal>
      )}
    </div>
  );
}

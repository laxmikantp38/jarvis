import { useState } from "react";
import type { CSSProperties } from "react";
import { Link, useNavigate } from "react-router-dom";
import { MachineMeter } from "../components/MachineMeter";
import { CloseButton, Modal } from "../components/Modal";
import { OwnerMenu } from "../components/OwnerMenu";
import { ShuttingDown, useShutdown } from "../components/shutdown";
import { StatusGroup } from "../components/status/StatusGroup";
import { change } from "../lib/api";
import { useLive } from "../lib/live";
import { fetchTalking, useTalking } from "../lib/talking";
import { setVoiceMuted, useVoiceLive } from "../lib/useHandsFree";
import { CameraWindow, useOfficeCamera } from "../pages/office/Camera";
import { Glyph } from "../pages/office/Glyph";
import type { GlyphName } from "../pages/office/Glyph";
import type { OfficeSpec } from "../pages/office/seats";
import { useChrome } from "./chrome";
import { FOOT } from "./frame";

const MORE = "rounded-xl border border-cyan/40 bg-[#0b1a2e] px-4 py-3 text-center hover:bg-cyan/15";

/** The one footer, fixed at the bottom of every page: the computer's state, the controls, and the owner. */
export function AppFooter({ office, scale, height }: { office: OfficeSpec; scale: number; height: number }) {
  const { overview } = useLive();
  const { chat, setChat, unread } = useChrome();
  const go = useNavigate();
  const voice = useVoiceLive();
  const paused = useTalking()?.paused === true;
  const camera = useOfficeCamera();
  const [open, setOpen] = useState<"" | "camera" | "more">("");
  const [busy, setBusy] = useState("");
  const [said, setSaid] = useState("");
  const name = overview?.name ?? "";
  const off = useShutdown(name);
  const note = said || off.error;
  const micOff = voice.muted || voice.state === "muted" || voice.state === "off" || !voice.enabled;
  const approvals = overview?.kpis.approvals ?? 0;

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

  const button = (key: string, name: GlyphName, label: string, run: () => void, on = false, dot = false) => (
    <button key={key} type="button" aria-label={label} title={label} aria-pressed={on} disabled={busy === key} onClick={run}
      className={`relative grid h-[58px] w-[58px] shrink-0 place-items-center rounded-full border-2 text-white hover:bg-white/10 disabled:opacity-50 ${on ? "" : "border-white/15 bg-white/[0.04]"}`}
      style={on ? { borderColor: office.accent, color: office.accent, boxShadow: `0 0 14px ${office.accent}` } : undefined}>
      <Glyph name={name} size={31} />
      {dot && <i className="absolute right-[3px] top-[3px] h-[13px] w-[13px] rounded-full bg-[#ff2d3d]" />}
    </button>
  );

  return (
    <footer data-testid="footer" className="app-footer fixed inset-x-0 bottom-0 z-30 border-t text-white" style={{ height, borderColor: `${office.accent}55`, background: "linear-gradient(0deg,#02071a,#040d24)", "--accent": office.accent } as CSSProperties}>
      <div className="flex items-center gap-4 px-[18px]" style={{ zoom: scale, height: FOOT - 1 }}>
        <div className="flex flex-1 justify-start"><StatusGroup /></div>
        <div role="group" aria-label="Office controls" data-testid="office-controls" className="flex shrink-0 items-center gap-[12px]">
          {button("mic", micOff ? "micOff" : "mic", micOff ? "Unmute the voice" : "Mute the voice", () => void mic(), !micOff)}
          {button("camera", camera.on ? "camera" : "cameraOff", "Camera", () => setOpen("camera"), camera.on)}
          {button("screen", "screen", "Desktop control", () => go("/desktop"))}
          {button("hand", paused ? "play" : "hand", paused ? "Resume the team" : "Pause the team", () => void hand(), paused)}
          {button("chat", "chat", "Message the team", () => setChat(!chat), chat, unread > 0 && !chat)}
          {button("more", "more", "More controls", () => setOpen("more"), false, approvals > 0)}
          <button type="button" data-testid="shutdown" aria-label="Shut down" title={`Shut down ${name} completely: the app, the voice, the team and every service`} disabled={off.busy || !name} onClick={() => void off.shutDown()}
            className="ml-[10px] flex h-[54px] shrink-0 items-center gap-2 whitespace-nowrap rounded-full bg-[#d3202f] px-[18px] text-[17px] font-medium shadow-[0_0_14px_rgba(255,45,61,0.5)] hover:bg-[#f02c3c] disabled:opacity-50">
            <Glyph name="power" size={26} />Shut down
          </button>
        </div>
        <div className="flex flex-1 items-center justify-end gap-3"><MachineMeter /><OwnerMenu /></div>
      </div>
      {off.stopped && <ShuttingDown name={name} />}
      {note && (
        <p role="status" className="absolute bottom-full left-1/2 mb-3 flex w-max max-w-[min(900px,92vw)] -translate-x-1/2 items-center gap-4 rounded-2xl border bg-[#0b1a2e] px-5 py-3 text-base" style={{ borderColor: office.accent }}>
          {note}<button type="button" aria-label="Dismiss" onClick={() => { setSaid(""); off.clearError(); }}>×</button>
        </p>
      )}
      {open === "camera" && <CameraWindow camera={camera} owner={overview?.owner || "Owner"} now={overview?.now} zone={overview?.zone} onClose={() => setOpen("")} />}
      {open === "more" && (
        <Modal label="Office controls" onClose={() => setOpen("")} className="w-[520px] p-5">
          <div className="mb-4 flex items-center justify-between"><h2 className="font-display text-lg font-bold">Office controls</h2><CloseButton onClick={() => setOpen("")} /></div>
          <div className="grid grid-cols-2 gap-3 text-sm font-semibold" onClick={() => setOpen("")}>
            <Link className={MORE} to="/office?open=meeting">Meeting room</Link>
            <Link className={MORE} to="/office?open=live">Live operations</Link>
            <Link className={MORE} to="/approvals">Waiting for you: {approvals}</Link>
            <Link className={MORE} to="/tasks">Active tasks: {overview?.kpis.active ?? 0}</Link>
          </div>
        </Modal>
      )}
    </footer>
  );
}

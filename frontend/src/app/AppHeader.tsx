import { useEffect, useState } from "react";
import type { CSSProperties } from "react";
import { Restarting, useRestart } from "../components/shutdown";
import { useLive } from "../lib/live";
import { setVoiceMuted, useVoiceLive } from "../lib/useHandsFree";
import { CameraWindow, useOfficeCamera } from "../pages/office/Camera";
import { Header } from "../pages/office/Header";
import { OFFICES, fit, systemOf } from "../pages/office/seats";
import { useChrome } from "./chrome";

/** Below this the letters would be too small to read; the office itself has room to be smaller. */
const LEAST = 0.6;

function useWindow() {
  const read = () => ({ width: window.innerWidth, height: window.innerHeight, page: document.documentElement.clientWidth || window.innerWidth });
  const [size, setSize] = useState(read);
  useEffect(() => {
    const update = () => setSize(read());
    const watch = typeof ResizeObserver === "function" ? new ResizeObserver(update) : null; // a scroll bar comes or goes
    watch?.observe(document.documentElement);
    window.addEventListener("resize", update);
    return () => {
      watch?.disconnect();
      window.removeEventListener("resize", update);
    };
  }, []);
  return size;
}

function Camera({ onClose }: { onClose: () => void }) {
  const { overview } = useLive();
  return <CameraWindow camera={useOfficeCamera()} owner={overview?.owner || "Owner"} now={overview?.now} zone={overview?.zone} onClose={onClose} />;
}

/** The office's own header, the same size and look, on every other page. The office draws it itself. */
export function AppHeader({ page, onChat }: { page: string; onChat: () => void }) {
  const { overview } = useLive();
  const voice = useVoiceLive();
  const { width, height, page: room } = useWindow();
  const { waiting } = useChrome();
  const again = useRestart(overview?.name ?? "");
  const [camera, setCamera] = useState(false);
  const system = systemOf(overview?.system);
  const office = OFFICES[system];
  const scale = Math.max(LEAST, fit(office, width, height).scale);
  const micOff = voice.muted || voice.state === "muted" || voice.state === "off" || !voice.enabled;
  const mic = () => void setVoiceMuted(voice.state === "dnd" ? false : !voice.muted);
  return (
    <div data-testid="topbar" data-waiting={waiting} className="sticky top-0 z-30 overflow-x-clip" style={{ height: office.header * scale }}>
      <div className="relative origin-top-left" style={{ width: room / scale, height: office.header, transform: `scale(${scale})`, "--accent": office.accent } as CSSProperties}>
        {overview && (
          <Header office={office} system={system} data={overview} online={overview.online ? overview.team.filter((m) => office.plate[m.key]).length + 1 : 0}
            micOff={micOff} onMic={mic} onCamera={() => setCamera(true)} meeting={false} onMeeting={() => {}} onLounge={() => {}}
            onRestart={() => void again.restart()} page={page} inOffice={false} onChat={onChat} />
        )}
      </div>
      {again.error && <p role="status" className="absolute right-4 top-full mt-2 rounded-xl border border-bad/60 bg-[#0b1a2e] px-4 py-2 text-sm">{again.error}</p>}
      {again.restarting && <Restarting name={overview?.name ?? ""} />}
      {camera && <Camera onClose={() => setCamera(false)} />}
    </div>
  );
}

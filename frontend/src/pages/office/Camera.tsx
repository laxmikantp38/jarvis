import { useState } from "react";
import type { ReactNode } from "react";
import { CloseButton, Modal } from "../../components/Modal";
import { change } from "../../lib/api";
import { CAMERA_URL, useCameraPicture } from "../../lib/camera";
import type { CameraBody } from "../../lib/camera";
import { useNow } from "../../lib/clock";
import { useResource } from "../../lib/resource";
import { Glyph } from "./Glyph";

function Live({ on }: { on: boolean }) {
  return (
    <span className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-bold ${on ? "border-ok/70 bg-ok/20 text-[#7dffc4]" : "border-white/25 bg-white/5 text-ink-dim"}`}>
      <span className={`h-2 w-2 rounded-full ${on ? "bg-ok shadow-[0_0_6px_#20D98A]" : "bg-ink-dim"}`} />{on ? "LIVE" : "OFF"}
    </span>
  );
}

/** The picture, or plainly why there is none; the owner's name and the time lie over it. */
function View({ picture, note, owner, time, children }: { picture: string; note: string; owner: string; time: string; children?: ReactNode }) {
  return (
    <div className="relative min-h-0 flex-1 overflow-hidden rounded-xl bg-[#04101f]">
      {picture ? (
        <img src={picture} alt="What the camera sees now" draggable={false} className="absolute inset-0 h-full w-full -scale-x-100 object-cover" />
      ) : (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 px-[8%] text-center" style={{ background: "radial-gradient(ellipse at 50% 40%, rgba(0,120,200,0.28), transparent 70%)" }}>
          <Glyph name="cameraOff" size={44} />
          <span className="leading-tight text-[#cfe9ff]">{note}</span>
        </div>
      )}
      {picture && <span className="absolute bottom-[4%] left-[3%] rounded-lg border border-ok/50 bg-[#06251d]/80 px-2.5 py-0.5 font-semibold text-[#a9ffd9]">{owner}</span>}
      <span className="absolute bottom-[4%] right-[3%] rounded-lg bg-[#04101f]/80 px-2 py-0.5 font-semibold text-white">{time}</span>
      {children}
    </div>
  );
}

export function useOfficeCamera() {
  const state = useResource<CameraBody>(CAMERA_URL, null, 3000);
  const on = state.data?.on === true;
  const wanted = state.data?.wanted === true;
  const id = state.data?.id ?? "CAM-01";
  const note = !state.data ? "Looking for the camera..." : on ? "Waiting for the first picture..." : wanted ? "No camera connected" : "Camera is off";
  return { state, on, wanted, note, id };
}
export type OfficeCamera = ReturnType<typeof useOfficeCamera>;

/** While the camera is on: a small live picture at the top centre. A click shows it large. */
export function CameraPreview({ camera, onOpen, left, top }: { camera: OfficeCamera; onOpen: () => void; left: number; top: number }) {
  const picture = useCameraPicture(camera.on, false);
  if (!camera.on) return null;
  return (
    <button type="button" data-testid="office-camera" onClick={onOpen} aria-label={`Live camera ${camera.id}, on. Show it large`} title="Click to enlarge"
      className="absolute z-10 overflow-hidden rounded-2xl border-2 bg-[#04101f] hover:brightness-110" style={{ left: left - 120, top, width: 240, height: 136, borderColor: "var(--accent)", boxShadow: "0 0 20px var(--accent)" }}>
      {picture && <img src={picture} alt="" draggable={false} className="h-full w-full -scale-x-100 object-cover" />}
      <span className="absolute left-2 top-2 rounded-full bg-[#04101f]/80 px-2 text-[14px] font-bold text-[#7dffc4]">● LIVE</span>
      <span data-testid="camera-id" className="absolute bottom-2 left-2 rounded-md bg-[#04101f]/85 px-2 text-[16px] font-bold tracking-wide text-white">{camera.id}</span>
    </button>
  );
}

/** The camera in the middle of the screen, 80 % of it, with its switch. */
export function CameraWindow({ camera, owner, now, zone, onClose }: { camera: OfficeCamera; owner: string; now?: string; zone?: string; onClose: () => void }) {
  const { state, on, wanted, note, id } = camera;
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const picture = useCameraPicture(on, true);
  const time = new Date(useNow(now)).toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", timeZone: zone });
  const flip = async () => {
    setBusy(true);
    const result = await change("POST", CAMERA_URL, { on: !wanted });
    setBusy(false);
    setSaid(result.ok ? "" : result.message);
    state.reload();
  };
  return (
    <Modal label="Live camera" onClose={onClose} className="flex flex-col gap-3 p-4" style={{ width: "80vw", height: "80vh", minWidth: 340, minHeight: 300 }}>
      <header className="flex items-center gap-3">
        <Glyph name="camera" size={26} />
        <h2 className="font-display text-xl font-bold">Live Camera</h2>
        <Live on={on} />
        <span className="text-sm font-bold tracking-wide text-ink-dim">{id}</span>
        <button type="button" disabled={busy || !state.data} onClick={() => void flip()} className="ml-auto rounded-lg border border-cyan/50 bg-cyan/10 px-3 py-1.5 text-sm font-semibold text-cyan hover:bg-cyan/20 disabled:opacity-40">
          {wanted ? "Turn camera off" : "Turn camera on"}
        </button>
        <CloseButton onClick={onClose} />
      </header>
      <View picture={picture} note={!on && wanted && state.data?.problem ? state.data.problem : note} owner={owner} time={time} />
      <p className="text-xs text-ink-dim">{said || "Shown on this computer only and never saved. Your personal assistant sees it only while you talk with them."}</p>
    </Modal>
  );
}

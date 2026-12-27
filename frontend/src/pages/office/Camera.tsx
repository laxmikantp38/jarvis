import { useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { CloseButton, Modal } from "../../components/Modal";
import { InLayer } from "../../components/fx/depth";
import { change } from "../../lib/api";
import { CAMERA_URL, useCameraPicture } from "../../lib/camera";
import type { CameraBody } from "../../lib/camera";
import { useNow } from "../../lib/clock";
import { useResource } from "../../lib/resource";
import { CAMERA, W, box } from "./geometry";

const ICON = "M4 8h3l2-3h6l2 3h3v11H4zM12 16a3 3 0 100-6 3 3 0 000 6z";

function CameraIcon({ off = false, size = "1.5em" }: { off?: boolean; size?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="#19d3ff" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" style={{ width: size, height: size }} aria-hidden className="shrink-0">
      <path d={ICON} />{off && <path d="M4 4l16 16" />}
    </svg>
  );
}

function Live({ on }: { on: boolean }) {
  return (
    <span className={`inline-flex shrink-0 items-center gap-[0.4em] rounded-full border px-[0.7em] py-[0.1em] text-[0.85em] font-bold ${on ? "border-ok/70 bg-ok/20 text-[#7dffc4]" : "border-white/25 bg-white/5 text-ink-dim"}`}>
      <span className={`h-[0.55em] w-[0.55em] rounded-full ${on ? "bg-ok shadow-[0_0_6px_#20D98A]" : "bg-ink-dim"}`} />{on ? "LIVE" : "OFF"}
    </span>
  );
}

/** The picture, or plainly why there is none; the owner's name and the time lie over it. */
function View({ picture, note, owner, time, children }: { picture: string; note: string; owner: string; time: string; children?: ReactNode }) {
  return (
    <div className="relative min-h-0 flex-1 overflow-hidden rounded-[0.7em] bg-[#04101f]">
      {picture ? (
        <img src={picture} alt="What the camera sees now" draggable={false} className="absolute inset-0 h-full w-full -scale-x-100 object-cover" />
      ) : (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-[0.5em] px-[8%] text-center" style={{ background: "radial-gradient(ellipse at 50% 40%, rgba(0,120,200,0.28), transparent 70%)" }}>
          <CameraIcon off size="2.6em" />
          <span className="leading-tight text-[#cfe9ff]">{note}</span>
        </div>
      )}
      {picture && <span className="absolute bottom-[4%] left-[3%] rounded-[0.5em] border border-ok/50 bg-[#06251d]/80 px-[0.7em] py-[0.15em] font-semibold text-[#a9ffd9]">{owner}</span>}
      <span className="absolute bottom-[4%] right-[3%] rounded-[0.5em] bg-[#04101f]/80 px-[0.6em] py-[0.15em] font-semibold text-white">{time}</span>
      {children}
    </div>
  );
}

/** The office's camera screen: small at the top centre; a click shows it in the middle, 60 % of the screen. */
export function OfficeCamera({ owner, now, zone }: { owner: string; now?: string; zone?: string }) {
  const state = useResource<CameraBody>(CAMERA_URL, null, 3000);
  const [large, setLarge] = useState(false);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const on = state.data?.on === true;
  const wanted = state.data?.wanted === true;
  const picture = useCameraPicture(on, large);
  const time = new Date(useNow(now)).toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", timeZone: zone });
  const note = !state.data ? "Looking for the camera..." : on ? "Waiting for the first picture..." : wanted ? "No camera connected" : "Camera is off";

  const flip = async () => {
    setBusy(true);
    const result = await change("POST", CAMERA_URL, { on: !wanted });
    setBusy(false);
    setSaid(result.ok ? "" : result.message);
    state.reload();
  };
  const glow: CSSProperties = { background: "linear-gradient(180deg, rgba(10,30,58,0.96), rgba(5,16,34,0.96))", boxShadow: "0 0 18px rgba(0,191,255,0.65), inset 0 0 14px rgba(0,191,255,0.15)" };
  return (
    <>
      <InLayer at="upper">
        <button
          type="button"
          data-testid="office-camera"
          onClick={() => setLarge(true)}
          aria-label={`Live camera, ${on ? "on" : note}. Show it large`}
          title="Click to enlarge"
          className="pointer-events-auto absolute flex flex-col gap-[0.4em] rounded-[1em] border-2 border-cyan/80 p-[0.6em] text-left text-white hover:brightness-110 focus-visible:outline focus-visible:outline-2 focus-visible:outline-white"
          style={{ ...box(...CAMERA), ...glow, fontSize: `${(11.5 / W) * 100}cqw` }}
        >
          <span className="flex w-full items-center gap-[0.5em] px-[0.2em]">
            <CameraIcon />
            <span className="truncate font-display text-[1.1em] font-bold">Live Camera</span>
            <span className="ml-auto"><Live on={on} /></span>
          </span>
          <View picture={large ? "" : picture} note={large ? "Shown large" : note} owner={owner} time={time} />
        </button>
      </InLayer>
      {large && (
        <Modal label="Live camera" onClose={() => setLarge(false)} className="flex flex-col gap-3 p-4" style={{ width: "60vw", height: "60vh", minWidth: 340, minHeight: 300 }}>
          <header className="flex items-center gap-3">
            <CameraIcon size="26px" />
            <h2 className="font-display text-xl font-bold">Live Camera</h2>
            <Live on={on} />
            <button type="button" disabled={busy || !state.data} onClick={() => void flip()} className="ml-auto rounded-lg border border-cyan/50 bg-cyan/10 px-3 py-1.5 text-sm font-semibold text-cyan hover:bg-cyan/20 disabled:opacity-40">
              {wanted ? "Turn camera off" : "Turn camera on"}
            </button>
            <CloseButton onClick={() => setLarge(false)} />
          </header>
          <View picture={picture} note={!on && wanted && state.data?.problem ? state.data.problem : note} owner={owner} time={time} />
          <p className="text-xs text-ink-dim">{said || "Shown on this computer only and never saved. Your personal assistant sees it only while you talk with them."}</p>
        </Modal>
      )}
    </>
  );
}

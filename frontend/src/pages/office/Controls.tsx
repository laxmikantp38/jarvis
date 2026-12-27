import { Glyph } from "./Glyph";
import type { GlyphName } from "./Glyph";
import { at } from "./seats";
import type { OfficeSpec, System } from "./seats";

export interface ControlsProps {
  office: OfficeSpec;
  system: System;
  micOff: boolean;
  cameraOn: boolean;
  paused: boolean;
  waiting: number;
  busy: string;
  onMic: () => void;
  onCamera: () => void;
  onScreen: () => void;
  onHand: () => void;
  onChat: () => void;
  onMore: () => void;
  onStop: () => void;
}

/** The round buttons at the bottom, where the design has them; each does one real thing. */
export function Controls(p: ControlsProps) {
  const mac = p.system === "mac";
  const [, y, , h] = p.office.bar;
  const size = mac ? 60 : 62;
  const button = (key: keyof OfficeSpec["buttons"], name: GlyphName, label: string, act: () => void, on = false, dot = false) => {
    const x = p.office.buttons[key];
    if (x === undefined) return null;
    return (
      <button key={key} type="button" aria-label={label} title={label} aria-pressed={on} disabled={p.busy === key} onClick={act}
        className={`absolute grid place-items-center rounded-full border-2 text-white hover:bg-white/10 disabled:opacity-50 ${on ? "" : mac ? "border-white/15 bg-[#0d1220]" : "border-transparent"}`}
        style={{ ...at([x - size / 2, y + h / 2 - size / 2, size, size]), ...(on ? { borderColor: p.office.accent, color: p.office.accent, boxShadow: `0 0 16px ${p.office.accent}` } : {}) }}>
        <Glyph name={name} size={36} />
        {dot && <i className="absolute right-[6px] top-[8px] h-[13px] w-[13px] rounded-full bg-[#ff2d3d]" />}
      </button>
    );
  };
  return (
    <div role="group" aria-label="Office controls" data-testid="office-controls">
      <div className="absolute rounded-full border-2" style={{ ...at([p.office.bar[0] - 2, y - 2, p.office.bar[2] + 4, h + 4]), background: mac ? "#070b16" : "#04101f", borderColor: mac ? "#3a4256" : "#1f9fc4", boxShadow: `0 0 18px ${p.office.accent}55` }} />
      {button("mic", p.micOff ? "micOff" : "mic", p.micOff ? "Unmute the voice" : "Mute the voice", p.onMic, !p.micOff)}
      {button("camera", p.cameraOn ? "camera" : "cameraOff", "Camera", p.onCamera, p.cameraOn)}
      {button("screen", "screen", "Desktop control", p.onScreen)}
      {button("hand", p.paused ? "play" : "hand", p.paused ? "Resume the team" : "Pause the team", p.onHand, p.paused)}
      {button("chat", "chat", "Message the team", p.onChat)}
      {button("more", "more", "More controls", p.onMore, false, p.waiting > 0)}
      <button type="button" data-testid="emergency-stop" aria-label="Emergency stop" title="Emergency stop: stops the voice, music, running actions and every open job" disabled={p.busy === "stop"} onClick={p.onStop}
        className="absolute flex items-center justify-center gap-2 rounded-full bg-[#d3202f] text-[20px] font-medium text-white shadow-[0_0_16px_rgba(255,45,61,0.6)] hover:bg-[#f02c3c] disabled:opacity-50" style={at(p.office.stop)}>
        <Glyph name="stop" size={mac ? 28 : 34} />{mac && "Stop all"}
      </button>
    </div>
  );
}

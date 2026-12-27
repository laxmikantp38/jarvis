import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useLive } from "../lib/live";
import { VOICE_COLOURS, fetchVoiceLive, setVoiceMuted, useVoiceLive } from "../lib/useHandsFree";
import type { VoiceLive } from "../lib/useHandsFree";
import { Chip, ITEM, type Tone } from "./status/Chip";

const MIC = "M12 3a3 3 0 013 3v6a3 3 0 01-6 0V6a3 3 0 013-3zM5 11a7 7 0 0014 0M12 18v3";
const MIC_OFF = `${MIC}M4 4l16 16`;

/** The talk's step (`phase`) as a short word and in full. */
const PHASE: Record<string, [string, string]> = {
  activated: ["Awake", "heard its name"],
  listening: ["Listening", "listening to you"],
  processing: ["Thinking", "working out what you said"],
  executing: ["Working", "doing what you asked"],
  responding: ["Speaking", "speaking"],
  follow_up: ["Listening", "still listening for a follow-up"],
  sleeping: ["Resting", "do not disturb"],
};

/** What the microphone is doing, in plain words. */
export function micWords(voice: VoiceLive, name: string): { value: string; detail: string; tone: Tone } {
  if (!voice.enabled) return { value: "Off", detail: "off", tone: "dim" };
  if (voice.state === "off") return { value: "Off", detail: "off while the system is off", tone: "dim" };
  if (voice.state === "muted" || voice.muted) return { value: "Muted", detail: "muted", tone: "bad" };
  if (voice.state === "error" || !voice.mic_ok) return { value: "No sound", detail: "no sound from the microphone", tone: "bad" };
  if (voice.state === "dnd") return { value: "Resting", detail: "do not disturb", tone: "warn" };
  const phase = PHASE[voice.phase] ?? (voice.state === "speaking" ? PHASE.responding : voice.state === "thinking" ? PHASE.processing : voice.state === "wake" ? PHASE.activated : voice.member ? PHASE.listening : null);
  if (phase) return { value: phase[0], detail: phase[1], tone: "info" };
  return { value: "Waiting", detail: name ? `waiting for its name, ${name}` : "waiting for its name", tone: "ok" };
}

/**
 * The top bar's microphone: the service's own voice on this computer, never the page's. Its details
 * mute it (the mic stream closes) or unmute it.
 */
export function HandsFree() {
  const { overview, connected } = useLive();
  const name = overview?.name ?? "";
  const voice = useVoiceLive();
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (connected) void fetchVoiceLive(); // the stream came back: whatever passed meanwhile is read again
  }, [connected]);

  const toggle = async () => {
    if (busy || !voice.enabled) return;
    setBusy(true);
    await setVoiceMuted(voice.state === "dnd" ? false : !voice.muted); // a click in do not disturb ends it
    setBusy(false);
  };

  const { value, detail, tone } = micWords(voice, name);
  const action = voice.state === "dnd" ? "End do not disturb" : voice.muted ? "Unmute the voice" : "Mute the voice";
  return (
    <Chip
      caption="Mic"
      value={<span data-testid="voice-status" aria-live="polite">{value}</span>}
      detail={detail}
      icon={voice.muted || !voice.enabled ? MIC_OFF : MIC}
      tone={tone}
      testid="hands-free"
      data={{ "data-status": voice.state }}
    >
      {(close) => (
        <>
          <p className="font-semibold" style={{ color: voice.enabled ? VOICE_COLOURS[voice.state] : undefined }}>Microphone: {detail}</p>
          {voice.text && <p className="mt-1 text-xs text-ink-dim">{voice.text}</p>}
          {voice.enabled ? (
            <button type="button" className={`${ITEM} mt-2 border border-cyan/40`} disabled={busy} onClick={() => void toggle()}>{action}</button>
          ) : (
            <p className="mt-1 text-xs text-ink-dim">Turn the voice on with [voice_app] enabled = true.</p>
          )}
          <Link to="/settings?section=voice" onClick={close} className="mt-2 inline-block text-xs font-semibold text-cyan underline">Voice settings</Link>
        </>
      )}
    </Chip>
  );
}

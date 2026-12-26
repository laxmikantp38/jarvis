import { useEffect, useState } from "react";
import { useLive } from "../lib/live";
import { VOICE_COLOURS, fetchVoiceLive, setVoiceMuted, useVoiceLive } from "../lib/useHandsFree";
import type { VoiceLive } from "../lib/useHandsFree";

/** The line by the icon: the service's own words, or a plain fallback before it has said anything. */
export function statusLine(voice: VoiceLive, name: string): string {
  if (voice.text) return voice.text;
  if (!voice.enabled) return "Voice is off";
  if (voice.state === "dnd") return `Do not disturb — say '${name}, I'm back'`;
  if (voice.muted) return "Muted";
  return name ? `Listening for '${name}'` : "Listening";
}

function title(voice: VoiceLive, line: string): string {
  if (!voice.enabled) return `${line}. Turn it on with [voice_app] enabled = true.`;
  if (voice.state === "error") return `${line}. Click to try again.`;
  if (voice.state === "dnd") return `${line}. Click to end do not disturb.`;
  return voice.muted ? `${line}. Click to listen again.` : `${line}. Click to mute (the mic closes).`;
}

/**
 * The header mic: the service's own voice, always listening by default. A click mutes it (the mic stream on
 * the PC closes) and another click unmutes it. The icon takes the state's colour, and a short line beside it
 * says what is happening.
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

  const line = statusLine(voice, name);
  const colour = VOICE_COLOURS[voice.state];
  const live = voice.enabled && !voice.muted && voice.mic_ok && voice.state !== "dnd";
  return (
    <div className="flex items-center gap-2">
      <button
        type="button"
        data-testid="hands-free"
        data-status={voice.state}
        aria-pressed={live}
        aria-label={voice.state === "dnd" ? "End do not disturb" : voice.muted ? "Unmute the voice" : "Mute the voice"}
        title={title(voice, line)}
        disabled={!voice.enabled || busy}
        onClick={() => void toggle()}
        style={{ color: colour, borderColor: `${colour}b3`, backgroundColor: `${colour}1f`, boxShadow: voice.enabled ? `0 0 16px ${colour}73` : undefined }}
        className="voice-mic relative grid h-10 w-10 shrink-0 place-items-center rounded-full border disabled:cursor-not-allowed disabled:opacity-60"
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden>
          <rect x="9" y="3" width="6" height="12" rx="3" fill={live ? "currentColor" : "none"} fillOpacity=".35" />
          <path d="M5 11a7 7 0 0014 0M12 18v3" />
          {(voice.muted || !voice.enabled) && <path d="M4 4l16 16" />}
        </svg>
        {live && <span aria-hidden className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full bg-bad shadow-[0_0_8px_rgba(255,77,94,0.9)]" />}
      </button>
      <span data-testid="voice-status" aria-live="polite" className="hidden max-w-[11rem] truncate text-[13px] xl:inline" style={{ color: colour }}>
        {line}
      </span>
    </div>
  );
}

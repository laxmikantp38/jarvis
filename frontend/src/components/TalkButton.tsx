import { useState } from "react";
import { useLive } from "../lib/live";
import { startTalk, useVoiceLive } from "../lib/useHandsFree";
import type { VoiceLive } from "../lib/useHandsFree";
import { micWords } from "./HandsFree";

/** Why a talk cannot be started now; empty when it can. */
function blocked(voice: VoiceLive): string {
  if (!voice.enabled || voice.state === "off") return "The voice is off";
  if (voice.muted || voice.state === "muted") return "The microphone is muted: unmute it from the Mic chip";
  if (voice.state === "dnd") return "Do not disturb is on: end it from the Mic chip";
  if (voice.state === "error" || !voice.mic_ok) return "No sound from the microphone";
  return "";
}

/** The app window's own way to start talking: the service's microphone listens, never the page's. */
export function TalkButton({ member, onError }: { member: string; onError: (why: string) => void }) {
  const name = useLive().overview?.name ?? "";
  const voice = useVoiceLive();
  const [starting, setStarting] = useState(false);
  const why = blocked(voice);
  const talking = !why && (voice.state === "wake" || voice.state === "thinking" || voice.state === "speaking" || voice.member !== "");
  const label = starting ? "Starting" : talking ? micWords(voice, name).value : "Talk";

  const talk = async () => {
    setStarting(true);
    onError(await startTalk(member));
    setStarting(false);
  };

  return (
    <button
      type="button"
      onClick={() => void talk()}
      disabled={Boolean(why) || talking || starting}
      title={why || (talking ? "A talk is open" : "Start talking, without saying the name")}
      data-state={why ? "blocked" : starting ? "starting" : talking ? "talking" : "ready"}
      className={`flex h-[58px] shrink-0 items-center gap-2 rounded-full border-2 px-4 text-sm font-semibold text-cyan ${talking || starting ? "animate-pulse border-cyan bg-cyan/15" : "border-cyan/70 bg-[#0b1a2e] shadow-[0_0_22px_rgba(0,191,255,0.45)] disabled:opacity-40"} disabled:cursor-not-allowed`}
    >
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden>
        <rect x="9" y="3" width="6" height="12" rx="3" fill="currentColor" fillOpacity=".35" />
        <path d="M5 11a7 7 0 0014 0M12 18v3" />
      </svg>
      <span aria-live="polite">{label}</span>
    </button>
  );
}

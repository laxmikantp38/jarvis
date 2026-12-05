/** Web Audio taps that feed the levels: the microphone while recording, the speaker while a reply plays. */
import { motionOn } from "./motion";
import { setMicAnalyser, setOutAnalyser } from "./voiceState";

let shared: AudioContext | null = null;
const none = () => undefined;

function context(): AudioContext | null {
  try {
    const w = window as unknown as { AudioContext?: typeof AudioContext; webkitAudioContext?: typeof AudioContext };
    const Ctor = w.AudioContext ?? w.webkitAudioContext;
    if (!Ctor) return null;
    shared ??= new Ctor();
    return shared;
  } catch {
    return null;
  }
}

/** Call from a click so the browser lets the context run (a reply that arrives later is then measurable). */
export function primeAudio(): void {
  if (!motionOn()) return;
  const c = context();
  if (c && c.state === "suspended") void c.resume().catch(none);
}

/** Measure the recording's level. Returns the function that stops measuring. */
export function tapMic(stream: MediaStream): () => void {
  if (!motionOn()) return none;
  const c = context();
  if (!c) return none;
  try {
    const source = c.createMediaStreamSource(stream);
    const analyser = c.createAnalyser();
    analyser.fftSize = 512;
    analyser.smoothingTimeConstant = 0.6;
    source.connect(analyser); // not to the speakers: the owner must not hear themselves
    setMicAnalyser(analyser);
    return () => {
      setMicAnalyser(null);
      try {
        source.disconnect();
      } catch {
        /* already gone */
      }
    };
  } catch {
    return none;
  }
}

/** Measure a clip's output level, only when the context is already running (a suspended one would mute the clip). */
export function tapOutput(player: HTMLMediaElement): () => void {
  if (!motionOn()) return none;
  const c = context();
  if (!c || c.state !== "running") return none;
  try {
    const source = c.createMediaElementSource(player);
    const analyser = c.createAnalyser();
    analyser.fftSize = 512;
    analyser.smoothingTimeConstant = 0.6;
    source.connect(analyser);
    analyser.connect(c.destination);
    setOutAnalyser(analyser);
    return () => {
      setOutAnalyser(null, analyser);
      try {
        source.disconnect();
        analyser.disconnect();
      } catch {
        /* already gone */
      }
    };
  } catch {
    return none;
  }
}

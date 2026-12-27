import { useEffect, useSyncExternalStore } from "react";

/**
 * The service's own voice, as the header mic icon, the screen glow and the office centrepiece see it.
 *
 * The voice runs inside the service on the PC's own mic and speaker; the browser never listens. Its state is
 * read once from `GET /api/voice/live`, then follows `voice.state` on the event stream (the LiveProvider hands
 * those here, so the many level updates never re-render the whole page). The mic icon mutes it with
 * `POST /api/voice/live {muted}`.
 */

/** "dnd" is do not disturb: the mic is open, but only "<name>, I'm back" (or a click on the mic) ends it. */
export type VoiceLiveState = "listening" | "wake" | "thinking" | "speaking" | "muted" | "dnd" | "error" | "off";

export interface VoiceLive {
  state: VoiceLiveState;
  /** The talk's finer step: idle, activated, listening, processing, executing, responding, follow_up, sleeping. */
  phase: string;
  muted: boolean;
  /** Who is talking (a first name), empty in the wake gate. */
  member: string;
  mic_ok: boolean;
  enabled: boolean;
  /** 0..1, the voice's loudness while speaking. */
  level: number;
  /** The short line by the mic icon. */
  text: string;
}

export const VOICE_EVENT = "voice.state";

/** The colour the screen shows for each state. */
export const VOICE_COLOURS: Record<VoiceLiveState, string> = {
  listening: "#00d4ff",
  wake: "#ffb547",
  thinking: "#ff6b00",
  speaking: "#20d98a",
  muted: "#ff3366",
  dnd: "#ff9500",
  error: "#ff3355",
  off: "#5a6878",
};

const STATES = new Set<string>(Object.keys(VOICE_COLOURS));

/** Before the service has answered: nothing is claimed, and nothing glows. */
export const UNKNOWN: VoiceLive = { state: "off", phase: "", muted: false, member: "", mic_ok: false, enabled: false, level: 0, text: "" };

let current: VoiceLive = UNKNOWN;
let known = false;
const listeners = new Set<() => void>();

/** A server body (or event data) as a state; anything malformed is ignored. */
export function voiceOf(body: unknown): VoiceLive | null {
  if (!body || typeof body !== "object") return null;
  const raw = body as Record<string, unknown>;
  if (typeof raw.state !== "string" || !STATES.has(raw.state)) return null;
  const level = typeof raw.level === "number" && Number.isFinite(raw.level) ? Math.max(0, Math.min(1, raw.level)) : 0;
  return {
    state: raw.state as VoiceLiveState,
    phase: typeof raw.phase === "string" ? raw.phase : "",
    muted: raw.muted === true,
    member: typeof raw.member === "string" ? raw.member : "",
    mic_ok: raw.mic_ok === true,
    enabled: raw.enabled !== false,
    level,
    text: typeof raw.text === "string" ? raw.text : "",
  };
}

export function setVoiceLive(next: VoiceLive): void {
  known = true;
  current = next;
  listeners.forEach((l) => l());
}

/** Called by the LiveProvider for every `voice.state` event. */
export function onVoiceEvent(data: unknown): void {
  const next = voiceOf(data);
  if (next) setVoiceLive(next);
}

export function voiceNow(): VoiceLive {
  return current;
}

export function voiceKnown(): boolean {
  return known;
}

/** For tests: forget everything. */
export function resetVoiceLive(): void {
  known = false;
  current = UNKNOWN;
  listeners.forEach((l) => l());
}

function subscribe(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export async function fetchVoiceLive(): Promise<void> {
  try {
    const response = await fetch("/api/voice/live", { headers: { Accept: "application/json" } });
    if (!response.ok) return;
    const next = voiceOf(await response.json());
    if (next) setVoiceLive(next);
  } catch {
    /* the service is not reachable; the icon keeps what it last knew */
  }
}

/** Mute or unmute; the answer is the new state. False when the service refused or could not be reached. */
export async function setVoiceMuted(muted: boolean): Promise<boolean> {
  try {
    const response = await fetch("/api/voice/live", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ muted }),
    });
    if (!response.ok) return false;
    const next = voiceOf(await response.json());
    if (next) setVoiceLive(next);
    return true;
  } catch {
    return false;
  }
}

/** Start a talk on the service's own microphone, without the wake word. Empty when it opened, else why not. */
export async function startTalk(member = ""): Promise<string> {
  try {
    const response = await fetch("/api/voice/live/talk", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(member ? { member } : {}),
    });
    const body = (await response.json().catch(() => null)) as { message?: unknown } | null;
    const next = voiceOf(body);
    if (next) setVoiceLive(next);
    if (response.ok) return "";
    return typeof body?.message === "string" && body.message ? body.message : "The talk could not be started.";
  } catch {
    return "The service cannot be reached.";
  }
}

/** The voice's state; the first user reads it from the service. */
export function useVoiceLive(): VoiceLive {
  useEffect(() => {
    if (!known) void fetchVoiceLive();
  }, []);
  return useSyncExternalStore(subscribe, voiceNow, () => UNKNOWN);
}

/** The service voice's state alone (cheap to compare), for components that only need the colour. */
export function useVoiceLiveState(): VoiceLiveState {
  return useSyncExternalStore(subscribe, () => current.state, () => UNKNOWN.state);
}

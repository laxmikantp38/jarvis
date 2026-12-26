import { useSyncExternalStore } from "react";
import { tapOutput } from "./audioTap";

/** Voice: the profile and voices the server lists, spoken replies and voice commands. The key never reaches here. */

export type Pronunciations = Record<string, { en?: string; hi?: string }>;

export interface VoiceProfile {
  hindi: string;
  english: string;
  rate: number;
  spoken_replies: boolean;
  eleven_english: string;
  eleven_hindi: string;
  pronounce: Pronunciations;
}

export interface EngineUse {
  today: number;
  total: number;
  calls: number;
}

export interface VoiceEngine {
  primary: string;
  fallback: string;
  primary_ready: boolean;
  primary_paused: boolean;
  last_engine: string;
  usage: Record<string, EngineUse>;
}

export interface VoiceInfo {
  name: string;
  language: "hi-IN" | "en-US";
  label: string;
}

export interface VoiceDoc {
  profile: VoiceProfile;
  voices: VoiceInfo[];
  error: string;
  eleven_voices: { name: string; label: string }[];
  eleven_error: string;
  engine: VoiceEngine;
}

export type CapabilityStatus = "works" | "unavailable" | "needs request" | "needs local GPU";

export interface CapabilityRow {
  id: string;
  label: string;
  status: CapabilityStatus;
  provider: string;
  model: string;
  checked_at: string;
  reason: string;
}

export const STATUS_TONE: Record<CapabilityStatus, "ok" | "bad" | "warn" | "dim"> = {
  works: "ok",
  unavailable: "bad",
  "needs request": "warn",
  "needs local GPU": "dim",
};

const SPOKEN_KEY = "assistant.spokenReplies";
export const MAX_SPOKEN = 1400;

/** The owner's own choice in this browser; null until they have made one. */
export function readSpoken(): boolean | null {
  try {
    const stored = window.localStorage.getItem(SPOKEN_KEY);
    return stored === null ? null : stored === "1";
  } catch {
    return null;
  }
}

export function writeSpoken(on: boolean): void {
  try {
    window.localStorage.setItem(SPOKEN_KEY, on ? "1" : "0");
  } catch {
    /* private mode: the choice lasts for this visit only */
  }
}

async function failure(response: Response, fallback: string): Promise<Error> {
  try {
    const body = (await response.json()) as { message?: string; detail?: string };
    return new Error(body.message || body.detail || fallback);
  } catch {
    return new Error(fallback);
  }
}

/** The text spoken in the saved voice (or a named one, or a sample sentence), as a WAV. */
export async function speakAudio(body: { text?: string; sample?: string; voice?: string }): Promise<Blob> {
  const response = await fetch("/api/voice/speak", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw await failure(response, `The voice could not speak (${response.status}).`);
  return response.blob();
}

/** A recording from the microphone, as words. `language` is en-IN or hi-IN. */
export async function transcribeAudio(recording: Blob, language: string): Promise<string> {
  const form = new FormData();
  const extension = recording.type.includes("ogg") ? "ogg" : recording.type.includes("wav") ? "wav" : "webm";
  form.append("audio", recording, `recording.${extension}`);
  form.append("language", language);
  const response = await fetch("/api/voice/transcribe", { method: "POST", body: form });
  if (!response.ok) throw await failure(response, `The recording could not be read (${response.status}).`);
  return ((await response.json()) as { text?: string }).text ?? "";
}

/** A clip being played: `finished` resolves when it ends (or could not start); `stop` cuts it short. */
export interface Playback {
  finished: Promise<void>;
  stop: () => void;
}

export function playAudio(blob: Blob): Playback {
  const url = URL.createObjectURL(blob);
  const player = new Audio(url);
  const untap = tapOutput(player);
  let end: () => void = () => undefined;
  const finished = new Promise<void>((resolve) => {
    end = () => {
      untap();
      URL.revokeObjectURL(url);
      resolve();
    };
  });
  player.onended = end;
  player.onerror = end;
  void Promise.resolve(player.play()).catch(end);
  return {
    finished,
    stop: () => {
      try {
        player.pause();
      } catch {
        /* already finished */
      }
      end();
    },
  };
}

export async function fetchVoiceProfile(): Promise<VoiceProfile> {
  const response = await fetch("/api/voice/profile", { headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error(`/api/voice/profile answered ${response.status}`);
  return ((await response.json()) as { profile: VoiceProfile }).profile;
}

/** The voice profile together with each team member's own voice id (member key to voice; the Chief of Staff has none). */
export async function fetchVoiceSetup(): Promise<{ profile: VoiceProfile; members: Record<string, string> }> {
  const response = await fetch("/api/voice/profile", { headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error(`/api/voice/profile answered ${response.status}`);
  const body = (await response.json()) as { profile: VoiceProfile; members?: Record<string, string> };
  return { profile: body.profile, members: body.members ?? {} };
}

// --- the voice language, shared by push-to-talk and hands-free -------------------

const LANGUAGE_KEY = "assistant.voiceLanguage";
const LANGUAGES = new Set(["", "en-IN", "hi-IN"]);

function readLanguage(): string {
  try {
    const stored = window.localStorage.getItem(LANGUAGE_KEY) ?? "";
    return LANGUAGES.has(stored) ? stored : "";
  } catch {
    return "";
  }
}

let language = typeof window === "undefined" ? "" : readLanguage();
const languageWatchers = new Set<() => void>();

/** "" (auto / Hinglish), "en-IN" or "hi-IN": the owner's choice in this browser. */
export function getVoiceLanguage(): string {
  return language;
}

export function setVoiceLanguage(next: string): void {
  if (!LANGUAGES.has(next) || next === language) return;
  language = next;
  try {
    window.localStorage.setItem(LANGUAGE_KEY, next);
  } catch {
    /* the choice lasts for this visit only */
  }
  languageWatchers.forEach((tell) => tell());
}

export function useVoiceLanguage(): string {
  return useSyncExternalStore(
    (tell) => {
      languageWatchers.add(tell);
      return () => void languageWatchers.delete(tell);
    },
    getVoiceLanguage,
    () => "",
  );
}

// --- hands-free: what it asks the conversation panel to do ------------------------

/** A spoken command for the panel to send as if typed, with its reply read aloud: detail is VoiceCommand. */
export const VOICE_COMMAND = "assistant:voice-command";
/** Stop the reply that is playing (and drop any queued behind it). */
export const STOP_SPEAKING = "assistant:stop-speaking";

export interface VoiceCommand {
  text: string;
  member: string;
}

// --- the browser's own speech recognition (Chrome and Edge) ----------------------

export interface RecognitionResult {
  isFinal: boolean;
  0: { transcript: string };
}

export interface Recognition {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  start(): void;
  stop(): void;
  abort?(): void;
  onresult: ((e: { resultIndex?: number; results: ArrayLike<RecognitionResult> }) => void) | null;
  onend: (() => void) | null;
  onerror: ((e: { error?: string }) => void) | null;
}

export function recogniser(): (new () => Recognition) | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as Record<string, unknown>;
  return (w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null) as (new () => Recognition) | null;
}

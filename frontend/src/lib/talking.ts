import { useEffect, useSyncExternalStore } from "react";
import { change } from "./api";

/**
 * Talking mode: while the owner talks or writes to the team, the team's work waits and then goes on.
 * Read once from `GET /api/talking`, then follows `talking.state` on the event stream.
 */
export interface TalkingState {
  talking: boolean;
  paused: boolean;
  /** "paused": by the owner's command, until his command. "running": kept on during this talk. */
  forced: string;
  held: string[];
  not_paused: string[];
  text: string;
}

export const TALKING_EVENT = "talking.state";
/** One "still typing" at most this often: enough to keep a 60 s quiet time from running out. */
export const TYPING_EVERY_MS = 8_000;

let current: TalkingState | null = null;
let typedAt = -Infinity;
const listeners = new Set<() => void>();

const words = (value: unknown): string[] => (Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : []);

export function onTalkingEvent(body: unknown): void {
  if (!body || typeof body !== "object") return;
  const raw = body as Record<string, unknown>;
  if (typeof raw.paused !== "boolean") return;
  current = {
    talking: raw.talking === true,
    paused: raw.paused,
    forced: typeof raw.forced === "string" ? raw.forced : "",
    held: words(raw.held),
    not_paused: words(raw.not_paused),
    text: typeof raw.text === "string" ? raw.text : "",
  };
  listeners.forEach((l) => l());
}

export async function fetchTalking(): Promise<void> {
  try {
    const response = await fetch("/api/talking", { headers: { Accept: "application/json" } });
    if (response.ok) onTalkingEvent(await response.json());
  } catch {
    /* the service is not reachable; what was last known stays */
  }
}

/** The owner is writing to the team: the first key already pauses its work. */
export function typing(now = Date.now()): void {
  if (now - typedAt < TYPING_EVERY_MS) return;
  typedAt = now;
  void change("POST", "/api/talking", { do: "typing" });
}

/** For tests: forget everything. */
export function resetTalking(): void {
  current = null;
  typedAt = -Infinity;
}

const subscribe = (fn: () => void) => {
  listeners.add(fn);
  return () => void listeners.delete(fn);
};

export function useTalking(): TalkingState | null {
  useEffect(() => void fetchTalking(), []);
  return useSyncExternalStore(subscribe, () => current);
}

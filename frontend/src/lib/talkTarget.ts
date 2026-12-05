import { useSyncExternalStore } from "react";

/**
 * Whom the owner is talking to in the conversation panel: one pick for the whole app, kept in
 * this browser. Other pages open the panel on a member with `openChat`.
 */
const KEY = "assistant.talkTo";
const SEEN_KEY = "assistant.talkSeen";
export const OPEN_CHAT = "assistant:open-chat";

function read(): string {
  try {
    return window.localStorage.getItem(KEY) || "chief";
  } catch {
    return "chief";
  }
}

let current = read();
const watchers = new Set<() => void>();

export function getTarget(): string {
  return current;
}

export function setTarget(member: string): void {
  if (member === current) return;
  current = member;
  try {
    window.localStorage.setItem(KEY, member);
  } catch {
    /* the pick lasts for this visit only */
  }
  watchers.forEach((tell) => tell());
}

export function useTarget(): string {
  return useSyncExternalStore(
    (tell) => {
      watchers.add(tell);
      return () => void watchers.delete(tell);
    },
    getTarget,
    () => "chief",
  );
}

/** Open the conversation panel with this member picked (the "Message" buttons). */
export function openChat(member: string): void {
  setTarget(member);
  window.dispatchEvent(new CustomEvent(OPEN_CHAT, { detail: member }));
}

export function readSeen(): Record<string, number> {
  try {
    const found = JSON.parse(window.localStorage.getItem(SEEN_KEY) ?? "{}") as Record<string, number>;
    return found && typeof found === "object" ? found : {};
  } catch {
    return {};
  }
}

/** The newest message of a thread the owner has looked at. */
export function markSeen(member: string, id: number): void {
  const seen = readSeen();
  if ((seen[member] ?? 0) >= id) return;
  try {
    window.localStorage.setItem(SEEN_KEY, JSON.stringify({ ...seen, [member]: id }));
  } catch {
    /* the dot may come back after a reload */
  }
}

import { useCallback, useEffect, useState } from "react";
import { getJson } from "./api";
import { useLive } from "./live";
import { readSeen } from "./talkTarget";

export interface ThreadLive {
  last: number;
  speaker: string;
  busy: boolean;
}

const POLL_MS = 4000;

/** Per member: the newest message and whether a chat job is running; read again on events and every few seconds. */
export function useThreads(): { threads: Record<string, ThreadLive>; reread: () => void } {
  const { lastEvent } = useLive();
  const [threads, setThreads] = useState<Record<string, ThreadLive>>({});
  const reread = useCallback(() => {
    getJson<{ members?: Record<string, ThreadLive> }>("/api/conversation/live")
      .then((body) => setThreads(body.members ?? {}))
      .catch(() => undefined);
  }, []);
  useEffect(() => {
    reread();
    const timer = window.setInterval(reread, POLL_MS);
    return () => window.clearInterval(timer);
  }, [reread]);
  useEffect(() => {
    if (lastEvent) reread();
  }, [lastEvent, reread]);
  return { threads, reread };
}

/** True for a member who posted after the owner last looked at their thread. */
export function isUnread(thread: ThreadLive | undefined, member: string, viewing: boolean): boolean {
  if (!thread || viewing || thread.speaker === "you" || thread.last === 0) return false;
  return thread.last > (readSeen()[member] ?? 0);
}

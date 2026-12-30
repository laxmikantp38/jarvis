import { useCallback, useEffect, useState } from "react";
import { change, getJson } from "../../lib/api";
import { useLive } from "../../lib/live";

export interface Meeting {
  id: string;
  topic: string;
  attendees: string[];
  started_at: string;
  minutes_at: string | null;
  ends_at: string;
}

const POLL_MS = 5000;

/** Whether a real meeting is on: read from the service, and re-read on its events and every few seconds. */
export function useMeeting() {
  const { lastEvent } = useLive();
  const [meeting, setMeeting] = useState<Meeting | null>(null);
  const [known, setKnown] = useState(false);
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    try {
      const body = await getJson<{ meeting: Meeting | null }>("/api/meeting");
      setMeeting(body.meeting ?? null);
      setKnown(true);
    } catch {
      /* the next poll or event tries again */
    }
  }, []);
  useEffect(() => {
    void load();
    const t = window.setInterval(() => void load(), POLL_MS);
    return () => window.clearInterval(t);
  }, [load]);
  useEffect(() => {
    if (lastEvent?.type.startsWith("meeting.")) void load();
  }, [lastEvent, load]);
  const toggle = useCallback(async () => {
    setBusy(true);
    try {
      await change("POST", meeting ? "/api/meeting/end" : "/api/meeting", meeting ? undefined : {});
    } finally {
      await load();
      setBusy(false);
    }
  }, [meeting, load]);
  return { meeting, known, busy, toggle };
}

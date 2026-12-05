import { useEffect, useRef, useState } from "react";
import { useLive } from "./live";
import { chiefBusyAfter, coreStateOf } from "./stateMap";
import type { CoreState } from "./stateMap";
import { useVoicePhase } from "./voiceState";

/** A missed "finished" event must not leave the core busy for ever. */
const BUSY_LIMIT_MS = 180_000;

/** Whether the chief has a job running, from its job events (so a command from Telegram counts too). */
function useChiefBusy(): boolean {
  const { lastEvent } = useLive();
  const [busy, setBusy] = useState(false);
  const seen = useRef(0);
  useEffect(() => {
    if (!lastEvent || lastEvent.id === seen.current) return;
    seen.current = lastEvent.id;
    setBusy((b) => chiefBusyAfter(b, lastEvent));
  }, [lastEvent]);
  useEffect(() => {
    if (!busy) return;
    const t = window.setTimeout(() => setBusy(false), BUSY_LIMIT_MS);
    return () => window.clearTimeout(t);
  }, [busy]);
  return busy;
}

/** The core's state from the command bar, the chief's real presence and its job events. */
export function useCoreState(): CoreState {
  const phase = useVoicePhase();
  const busy = useChiefBusy();
  const chief = useLive().overview?.team.find((m) => m.key === "chief");
  return coreStateOf(phase, chief?.state ?? "idle", busy);
}

/** Whether any employee has a running or planning job, from the overview's real presence. */
export function useAnyEmployeeWorking(): boolean {
  const team = useLive().overview?.team ?? [];
  return team.some((m) => m.key !== "chief" && (m.state === "working" || m.state === "thinking"));
}

import { useEffect, useRef, useState } from "react";
import { change } from "../lib/api";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";

export type PowerState = "on" | "pausing" | "off";

export interface PowerBody {
  state: PowerState;
  since: string | null;
  running: number;
}

const LOOK: Record<PowerState, string> = {
  on: "border-ok/60 bg-ok/10 text-ok shadow-[0_0_16px_rgba(32,217,138,0.35)]",
  pausing: "border-warn/60 bg-warn/10 text-warn shadow-[0_0_16px_rgba(255,181,71,0.3)]",
  off: "border-white/25 bg-white/5 text-ink-dim",
};

/** What the pill says: ON, PAUSING (n) or OFF. */
export function powerLabel(power: PowerBody): string {
  if (power.state === "pausing") return `PAUSING (${power.running})`;
  return power.state === "on" ? "ON" : "OFF";
}

const OFF_CONFIRM =
  "Turn off? No scheduled firings, marketing run, queued work, alarms or new AI requests until you turn it back on. Running jobs finish their current step first, and outgoing messages are held, not lost.";
const STOP_CONFIRM =
  "Emergency stop: turn off, cancel every open job and silence any ringing alarm. Cancelled jobs cannot be resumed. Continue?";

/** The header's ON / PAUSING / OFF switch: the same pause as Settings > System, one click away. */
export function PowerSwitch() {
  const { overview } = useLive();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const [state, setState] = useState<PowerState | null>(null);
  // Faster while a job is still finishing its step, so PAUSING turns OFF soon after it parks.
  const power = useResource<PowerBody>("/api/system/power", overview?.paused ?? null, state === "pausing" ? 3000 : 15_000);
  const box = useRef<HTMLDivElement>(null);
  const current = power.data;

  useEffect(() => setState(current?.state ?? null), [current?.state]);

  useEffect(() => {
    if (!open) return;
    const away = (event: MouseEvent) => {
      if (box.current && !box.current.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);

  if (!current || !(current.state in LOOK)) return null; // nothing to show until a real answer

  const act = async (url: string, payload: unknown, confirm?: string) => {
    if (busy || (confirm && !window.confirm(confirm))) return;
    setBusy(true);
    const result = await change("POST", url, payload);
    setBusy(false);
    setOpen(false);
    setSaid(result.message);
    power.reload();
  };

  const item = "block w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-white/10 disabled:cursor-not-allowed disabled:opacity-40";
  return (
    <div ref={box} className="relative">
      <button
        type="button"
        data-testid="power-switch"
        data-state={current.state}
        aria-haspopup="menu"
        aria-expanded={open}
        title={said || (current.state === "on" ? "Running. Click to turn off." : current.state === "pausing" ? "Finishing the current step, then off." : "Off. Click to turn on.")}
        onClick={() => setOpen((o) => !o)}
        className={`flex items-center gap-2 rounded-xl border px-3.5 py-2 text-sm font-semibold tracking-wide ${LOOK[current.state]}`}
      >
        <span aria-hidden className="h-2.5 w-2.5 rounded-full bg-current shadow-[0_0_8px_currentColor]" />
        {powerLabel(current)}
      </button>
      {open && (
        <div role="menu" aria-label="Power" className="absolute right-0 top-full z-30 mt-2 w-56 rounded-xl border border-cyan/30 bg-[#0b1a2e] p-1.5 shadow-[0_0_18px_rgba(0,191,255,0.25)]">
          {current.state === "on" ? (
            <button type="button" role="menuitem" className={item} disabled={busy} onClick={() => void act("/api/system/power", { state: "off" }, OFF_CONFIRM)}>
              Turn off
            </button>
          ) : (
            <button type="button" role="menuitem" className={item} disabled={busy} onClick={() => void act("/api/system/power", { state: "on" })}>
              Turn on
            </button>
          )}
          <button type="button" role="menuitem" className={`${item} text-bad`} disabled={busy} onClick={() => void act("/api/system/stop", { confirm: true }, STOP_CONFIRM)}>
            Emergency stop
          </button>
        </div>
      )}
      {said && !open && (
        <div role="status" className="absolute right-0 top-full z-30 mt-2 flex w-80 items-start gap-2 rounded-xl border border-cyan/30 bg-[#0b1a2e] p-3 text-xs text-ink shadow-[0_0_18px_rgba(0,191,255,0.25)]">
          <span className="min-w-0 flex-1">{said}</span>
          <button type="button" aria-label="Dismiss" className="text-ink-dim hover:text-ink" onClick={() => setSaid("")}>Ã—</button>
        </div>
      )}
    </div>
  );
}

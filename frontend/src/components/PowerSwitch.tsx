import { useEffect, useState } from "react";
import { change } from "../lib/api";
import { systemHealth } from "../lib/health";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import { Restarting, ShuttingDown, useRestart, useShutdown } from "./shutdown";
import { Chip, ITEM, type Tone } from "./status/Chip";
import { emergencyStop } from "./status/emergency";
import { StatusPill } from "./StatusPill";

export type PowerState = "on" | "pausing" | "off";

export interface PowerBody {
  state: PowerState;
  since: string | null;
  running: number;
}

const ICON = "M12 3v9M6.3 6.3a8 8 0 1011.4 0";

/** What the chip says: On, Pausing (n) or Off. */
export function powerLabel(power: PowerBody): string {
  if (power.state === "pausing") return Number.isFinite(power.running) ? `Pausing ${power.running}` : "Pausing";
  return power.state === "on" ? "On" : "Off";
}

const OFF_CONFIRM =
  "Turn off? No scheduled firings, marketing run, queued work, alarms or new AI requests until you turn it back on. Running jobs finish their current step first, and outgoing messages are held, not lost.";
const STOP_CONFIRM =
  "Emergency stop: turn off, cancel every open job and silence any ringing alarm. Cancelled jobs cannot be resumed. Continue?";

/** The system's ON / PAUSING / OFF switch and its health (the same pause as Settings > System), and the full shutdown. */
export function PowerSwitch() {
  const { overview, connected, error, checks } = useLive();
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const name = overview?.name ?? "";
  const shutdown = useShutdown(name);
  const again = useRestart(name);
  const [state, setState] = useState<PowerState | null>(null);
  // Faster while a job is still finishing its step, so PAUSING turns OFF soon after it parks.
  const power = useResource<PowerBody>("/api/system/power", overview?.paused ?? null, state === "pausing" ? 3000 : 15_000);
  const current = power.data;

  useEffect(() => setState(current?.state ?? null), [current?.state]);

  if (!current || !["on", "pausing", "off"].includes(current.state)) return null; // nothing to show until a real answer

  const health = systemHealth({ online: Boolean(overview?.online), connected, error, checks: checks ?? [] });
  const limited = current.state === "on" && !health.healthy;
  const tone: Tone = current.state === "off" ? "bad" : current.state === "pausing" || limited ? "warn" : "ok";
  const detail =
    current.state === "on"
      ? limited ? "on, running with limits" : "on"
      : current.state === "pausing" ? "finishing the current step, then off" : "off";

  const act = async (run: () => ReturnType<typeof change>, confirm?: string) => {
    if (busy || (confirm && !window.confirm(confirm))) return;
    setBusy(true);
    const result = await run();
    setBusy(false);
    setSaid(result.message);
    power.reload();
  };

  if (shutdown.stopped) return <ShuttingDown name={name} />;
  if (again.restarting) return <Restarting name={name} />;

  return (
    <Chip caption="System" value={powerLabel(current)} detail={detail} icon={ICON} tone={tone} popup="menu" testid="power-switch" data={{ "data-state": current.state }} said={shutdown.error || again.error || said} onDismiss={() => { setSaid(""); shutdown.clearError(); again.clearError(); }}>
      {(close) => (
        <>
          <div className="mb-2 flex justify-center">
            <StatusPill healthy={health.healthy} paused={Boolean(overview?.paused)} passed={health.passed} total={health.total} />
          </div>
          {current.state === "on" ? (
            <button type="button" role="menuitem" className={ITEM} disabled={busy} onClick={() => { close(); void act(() => change("POST", "/api/system/power", { state: "off" }), OFF_CONFIRM); }}>
              Pause all work
              <span className="block text-xs text-ink-dim">The app stays open. Turn it back on here.</span>
            </button>
          ) : (
            <button type="button" role="menuitem" className={ITEM} disabled={busy} onClick={() => { close(); void act(() => change("POST", "/api/system/power", { state: "on" })); }}>
              Turn on
            </button>
          )}
          <button type="button" role="menuitem" className={`${ITEM} text-bad`} disabled={busy} onClick={() => { close(); void act(emergencyStop, STOP_CONFIRM); }}>
            Emergency stop
            <span className="block text-xs text-ink-dim">Pause now and cancel every open job.</span>
          </button>
          <button type="button" role="menuitem" data-testid="system-restart" className={`${ITEM} mt-2 border border-cyan/50 bg-cyan/10 font-semibold text-cyan`} disabled={!name} onClick={() => { close(); void again.restart(); }}>
            Restart {name}
            <span className="block text-xs font-normal text-ink-dim">Closes everything and opens it again by itself.</span>
          </button>
          <button type="button" role="menuitem" data-testid="system-shutdown" className={`${ITEM} mt-2 border border-bad/60 bg-bad/15 font-semibold text-bad`} disabled={shutdown.busy || !name} onClick={() => { close(); void shutdown.shutDown(); }}>
            Shut down {name} completely
            <span className="block text-xs font-normal text-ink-dim">Closes the app and stops everything until you open it again.</span>
          </button>
        </>
      )}
    </Chip>
  );
}

import { useState } from "react";
import { change } from "../lib/api";

/** The desktop window's bridge (pywebview); absent in a browser tab. */
interface DesktopBridge {
  pywebview?: { api?: { quit?: () => Promise<unknown> } };
}

export function quitConfirm(name: string): string {
  return `Stop ${name} completely? Voice, team work, Telegram and reminders stop until you open ${name} again.`;
}

export function restartConfirm(name: string): string {
  return `Restart ${name}? Everything closes and opens again by itself in about half a minute. A job the team is on now is interrupted.`;
}

/** Close the desktop window; in a browser tab, try to close the tab (allowed only for some tabs). */
async function closeWindow(): Promise<void> {
  const bridge = (window as unknown as DesktopBridge).pywebview?.api?.quit;
  if (bridge) {
    await bridge();
    return;
  }
  window.close();
}

const LOOK_MS = 2000;

/** In a browser tab, which cannot be opened again from outside: load the page once the new service answers. */
async function reloadWhenBack(): Promise<void> {
  let gone = false;
  for (;;) {
    await new Promise((resolve) => setTimeout(resolve, LOOK_MS));
    const up = await fetch("/api/system/power", { cache: "no-store" }).then((r) => r.ok, () => false);
    if (up && gone) return window.location.reload();
    gone ||= !up;
  }
}

/** Closes the service and the window after a yes, and has both opened again. */
export function useRestart(name: string) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const restart = async () => {
    if (busy || !window.confirm(restartConfirm(name))) return;
    setError("");
    setBusy(true);
    const result = await change("POST", "/api/system/restart", { confirm: true, source: "app" });
    if (!result.ok) {
      setBusy(false);
      setError(result.message);
      return;
    }
    const bridge = (window as unknown as DesktopBridge).pywebview?.api?.quit;
    if (bridge) await bridge();
    else await reloadWhenBack();
  };
  return { restarting: busy, error, restart, clearError: () => setError("") };
}

/** Stops the whole service after a yes: used by the System chip and the owner menu. */
export function useShutdown(name: string) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [stopped, setStopped] = useState(false);

  const shutDown = async () => {
    if (busy || !window.confirm(quitConfirm(name))) return;
    setError("");
    setBusy(true);
    const result = await change("POST", "/api/system/quit", { confirm: true, source: "app" });
    setBusy(false);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    setStopped(true);
    await closeWindow();
  };

  return { busy, error, stopped, shutDown, clearError: () => setError("") };
}

/** Covers the screen while everything closes and opens again. */
export function Restarting({ name }: { name: string }) {
  return (
    <div role="alert" className="fixed inset-0 z-[100] grid place-items-center bg-[#050e1c]/95 text-center">
      <div>
        <p className="font-display text-xl font-bold">{name} is restarting...</p>
        <p className="mt-2 text-sm text-ink-dim">It opens again by itself in about half a minute.</p>
      </div>
    </div>
  );
}

/** Covers the screen once the service is stopping. */
export function ShuttingDown({ name }: { name: string }) {
  return (
    <div role="alert" className="fixed inset-0 z-[100] grid place-items-center bg-[#050e1c]/95 text-center">
      <div>
        <p className="font-display text-xl font-bold">{name} is shutting down.</p>
        <p className="mt-2 text-sm text-ink-dim">Open {name} again (desktop icon or Start menu) to start everything.</p>
      </div>
    </div>
  );
}

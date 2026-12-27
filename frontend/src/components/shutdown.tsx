import { useState } from "react";
import { change } from "../lib/api";

/** The desktop window's bridge (pywebview); absent in a browser tab. */
interface DesktopBridge {
  pywebview?: { api?: { quit?: () => Promise<unknown> } };
}

export function quitConfirm(name: string): string {
  return `Stop ${name} completely? Voice, team work, Telegram and reminders stop until you open ${name} again.`;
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

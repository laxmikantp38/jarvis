import { useEffect, useRef, useState } from "react";
import { change } from "../lib/api";
import { useLive } from "../lib/live";

/** The desktop window's bridge (pywebview); absent in a browser tab. */
interface DesktopBridge {
  pywebview?: { api?: { quit?: () => Promise<unknown> } };
}

export function quitConfirm(name: string): string {
  return `Stop ${name} completely? Voice, team work, Telegram and reminders stop until you open ${name} again.`;
}

/** The owner's picture from the design; initials if it cannot load. */
function OwnerPhoto({ owner }: { owner: string }) {
  const [broken, setBroken] = useState(false);
  if (!broken) {
    return <img src="/assets/studio/design/owner.webp" alt="" onError={() => setBroken(true)} className="h-11 w-11 rounded-full object-cover ring-2 ring-white/80" />;
  }
  return (
    <span className="grid h-11 w-11 place-items-center rounded-full font-display text-sm font-bold text-white" style={{ background: "radial-gradient(circle at 30% 25%, #00BFFF, #895CFF 80%)", boxShadow: "0 0 0 2px #00BFFF88, 0 0 14px #00BFFF55" }}>
      {owner.slice(0, 1).toUpperCase()}
    </span>
  );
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

/** The owner chip at the top right, with its menu: Quit stops the whole service. */
export function OwnerMenu() {
  const { overview } = useLive();
  const owner = overview?.owner ?? "Owner";
  const name = overview?.name ?? "";
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const [stopped, setStopped] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const away = (event: MouseEvent) => {
      if (box.current && !box.current.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);

  const quit = async () => {
    setOpen(false);
    if (busy || !window.confirm(quitConfirm(name))) return;
    setBusy(true);
    const result = await change("POST", "/api/system/quit", { confirm: true, source: "app" });
    setBusy(false);
    if (!result.ok) {
      setSaid(result.message);
      return;
    }
    setStopped(true);
    await closeWindow();
  };

  return (
    <div className="hidden items-center gap-2 md:flex">
    <button
      type="button"
      data-testid="shutdown-button"
      aria-label={`Shut down ${name}`}
      title={`Shut down ${name} completely: this screen, the service and everything it runs`}
      disabled={busy || !name}
      onClick={() => void quit()}
      className="flex items-center gap-2 rounded-2xl border border-bad/50 bg-[#2a0f18]/80 px-3 py-2.5 text-sm font-semibold text-bad shadow-[0_0_12px_rgba(255,77,109,0.18)] hover:border-bad hover:bg-[#3a1220] disabled:cursor-not-allowed disabled:opacity-40"
    >
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden><path d="M12 3v9M6.3 6.3a8 8 0 1011.4 0" /></svg>
      Shut down
    </button>
    <div ref={box} className="relative">
      <button
        type="button"
        data-testid="owner-menu"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-3 rounded-2xl border border-cyan/30 bg-[#0b1a2e]/80 py-1.5 pl-2 pr-3 text-left shadow-[0_0_14px_rgba(0,191,255,0.15)] hover:border-cyan/60"
      >
        <OwnerPhoto owner={owner} />
        <span className="leading-tight">
          <span className="block text-sm font-semibold">{owner}</span>
          <span className="block text-xs text-ink-dim">Owner &amp; CEO</span>
        </span>
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" className={`text-ink-dim ${open ? "rotate-180" : ""}`} aria-hidden><path d="M6 9l6 6 6-6" /></svg>
      </button>
      {open && (
        <div role="menu" aria-label="Owner" className="absolute right-0 top-full z-30 mt-2 w-56 rounded-xl border border-cyan/30 bg-[#0b1a2e] p-1.5 shadow-[0_0_18px_rgba(0,191,255,0.25)]">
          <button type="button" role="menuitem" disabled={busy || !name} onClick={() => void quit()} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-bad hover:bg-white/10 disabled:cursor-not-allowed disabled:opacity-40">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden><path d="M12 3v9M6.3 6.3a8 8 0 1011.4 0" /></svg>
            Quit {name}
          </button>
        </div>
      )}
      {said && !open && (
        <div role="status" className="absolute right-0 top-full z-30 mt-2 flex w-80 items-start gap-2 rounded-xl border border-cyan/30 bg-[#0b1a2e] p-3 text-xs text-ink shadow-[0_0_18px_rgba(0,191,255,0.25)]">
          <span className="min-w-0 flex-1">{said}</span>
          <button type="button" aria-label="Dismiss" className="text-ink-dim hover:text-ink" onClick={() => setSaid("")}>×</button>
        </div>
      )}
      {stopped && (
        <div role="alert" className="fixed inset-0 z-[100] grid place-items-center bg-[#050e1c]/95 text-center">
          <div>
            <p className="font-display text-xl font-bold">{name} is shutting down.</p>
            <p className="mt-2 text-sm text-ink-dim">Open {name} again (desktop icon or Start menu) to start everything.</p>
          </div>
        </div>
      )}
    </div>
    </div>
  );
}

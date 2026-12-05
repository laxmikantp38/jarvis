/** A small round switch. Read-only (no handler) when the setting has no API to change it. */
export function Switch({ on, label, onFlip, busy }: { on: boolean; label: string; onFlip?: () => void; busy?: boolean }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={label}
      disabled={busy || !onFlip}
      onClick={onFlip}
      className={`relative h-6 w-11 shrink-0 rounded-full transition-colors disabled:cursor-default ${on ? "bg-cyan shadow-[0_0_12px_rgba(0,191,255,0.6)]" : "bg-white/15"} ${busy ? "opacity-50" : ""}`}
    >
      <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white transition-all ${on ? "left-[1.375rem]" : "left-0.5"}`} />
    </button>
  );
}

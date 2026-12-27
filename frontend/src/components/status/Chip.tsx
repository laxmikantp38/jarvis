import { useEffect, useId, useRef, useState } from "react";
import type { ReactNode } from "react";

/** How a chip reads at a glance. The words say the same, so colour is never the only sign. */
export type Tone = "ok" | "warn" | "bad" | "info" | "dim";

const TONE: Record<Tone, string> = {
  ok: "border-ok/50 bg-ok/10 text-ok",
  warn: "border-warn/60 bg-warn/10 text-warn",
  bad: "border-bad/60 bg-bad/15 text-bad",
  info: "border-cyan/50 bg-cyan/10 text-cyan",
  dim: "border-white/15 bg-white/5 text-ink-dim",
};

export const CHIP = "flex h-[52px] w-[62px] shrink-0 flex-col items-center justify-center gap-[1px] rounded-xl border leading-none 2xl:w-[68px]";
export const POPOVER = "absolute right-0 top-full z-30 mt-2 w-64 rounded-xl border border-cyan/30 bg-[#0b1a2e] p-3 text-left text-sm text-ink shadow-[0_0_18px_rgba(0,191,255,0.25)]";
export const ITEM = "block w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-white/10 disabled:cursor-not-allowed disabled:opacity-40";

export function ChipIcon({ d }: { d: string }) {
  return (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d={d} />
    </svg>
  );
}

interface Props {
  /** The small word that says what this is ("Mic"). */
  caption: string;
  /** The short state ("Muted"). */
  value: ReactNode;
  /** The state in full, for the tooltip and screen readers. */
  detail: string;
  icon: string;
  tone: Tone;
  testid: string;
  data?: Record<string, string>;
  popup?: "menu" | "dialog";
  /** The panel; it gets a function that closes it. */
  children: (close: () => void) => ReactNode;
  /** Shown under the chip while the panel is shut (an answer from the server). */
  said?: string;
  onDismiss?: () => void;
}

/** One status in the top bar: an icon and two short words, with the details on click. */
export function Chip({ caption, value, detail, icon, tone, testid, data, popup = "dialog", children, said, onDismiss }: Props) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useId();

  useEffect(() => {
    if (!open) return;
    const away = (event: MouseEvent) => {
      if (box.current && !box.current.contains(event.target as Node)) setOpen(false);
    };
    const key = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", key);
    };
  }, [open]);

  return (
    <div
      ref={box}
      className="relative"
      onBlur={(e) => {
        if (e.relatedTarget && !box.current?.contains(e.relatedTarget as Node)) setOpen(false);
      }}
    >
      <button
        ref={button}
        type="button"
        data-testid={testid}
        {...data}
        aria-haspopup={popup}
        aria-expanded={open}
        aria-controls={open ? panel : undefined}
        aria-label={`${caption}: ${detail}`}
        title={`${caption}: ${detail}`}
        onClick={() => setOpen((o) => !o)}
        className={`${CHIP} ${TONE[tone]}`}
      >
        <ChipIcon d={icon} />
        <span className="text-[9px] font-semibold uppercase tracking-wide text-ink-dim">{caption}</span>
        <span className="whitespace-nowrap text-[11px] font-bold">{value}</span>
      </button>
      {open && (
        <div id={panel} role={popup} aria-label={caption} className={POPOVER}>
          {children(() => setOpen(false))}
        </div>
      )}
      {said && !open && (
        <div role="status" className={`${POPOVER} flex w-80 items-start gap-2 !text-xs`}>
          <span className="min-w-0 flex-1">{said}</span>
          <button type="button" aria-label="Dismiss" className="text-ink-dim hover:text-ink" onClick={onDismiss}>×</button>
        </div>
      )}
    </div>
  );
}

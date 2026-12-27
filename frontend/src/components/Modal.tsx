import { useEffect, useRef } from "react";
import type { CSSProperties, ReactNode } from "react";
import { createPortal } from "react-dom";

const FOCUSABLE = "a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex='-1'])";

/**
 * A window in the middle of the screen. Escape, the cross and a click beside it close it; the keyboard stays
 * inside and returns to where it was. It is drawn on the page's body, so a page's own scaling never sizes it.
 */
export function Modal({ label, onClose, children, className = "", style }: { label: string; onClose: () => void; children: ReactNode; className?: string; style?: CSSProperties }) {
  const panel = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    panel.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") return close.current();
      if (e.key !== "Tab" || !panel.current) return;
      const found = panel.current.querySelectorAll<HTMLElement>(FOCUSABLE);
      const [first, last] = [found[0], found[found.length - 1]];
      const here = document.activeElement;
      const leaving = !panel.current.contains(here) || here === (e.shiftKey ? first : last) || here === panel.current;
      if (!first || !leaving) return;
      e.preventDefault();
      (e.shiftKey ? last : first).focus();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      before?.focus?.();
    };
  }, []);
  return createPortal(
    <div className="fixed inset-0 z-50 grid place-items-center p-4">
      <div className="absolute inset-0 bg-black/65" onClick={() => close.current()} aria-hidden data-testid="modal-backdrop" />
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        tabIndex={-1}
        className={`modal-in relative max-h-[92vh] max-w-full rounded-[18px] border-2 border-cyan/70 bg-[#071321] shadow-[0_0_44px_rgba(0,191,255,0.45)] outline-none ${className}`}
        style={style}
      >
        {children}
      </div>
    </div>,
    document.body,
  );
}

export function CloseButton({ onClick }: { onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} aria-label="Close" className="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-white/15 text-ink-dim hover:border-cyan/60 hover:text-white">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden><path d="M6 6l12 12M18 6L6 18" /></svg>
    </button>
  );
}

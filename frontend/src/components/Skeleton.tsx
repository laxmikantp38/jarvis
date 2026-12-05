import { useEffect, useState } from "react";
import type { CSSProperties } from "react";

/** A loading placeholder: a soft block that shimmers while animations are on. Never a spinner. */
export function Skeleton({ className = "", style }: { className?: string; style?: CSSProperties }) {
  return <span aria-hidden data-testid="skeleton" className={`skel ${className}`} style={style} />;
}

/** "just now", "12s ago", "3m ago", from a time in ms. */
export function agoShort(then: number, now: number): string {
  const s = Math.max(0, Math.round((now - then) / 1000));
  if (s < 5) return "just now";
  if (s < 60) return `${s}s ago`;
  const m = Math.round(s / 60);
  return m < 60 ? `${m}m ago` : `${Math.round(m / 60)}h ago`;
}

/** Live freshness of a data tile: "Updated 12s ago", ticking on its own. Nothing before the first answer. */
export function Fresh({ at }: { at: number | null }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 5000);
    return () => window.clearInterval(timer);
  }, []);
  if (at === null) return null;
  return (
    <span className="shrink-0 whitespace-nowrap text-[10.5px] text-ink-dim" title={new Date(at).toLocaleTimeString()}>
      Updated {agoShort(at, Math.max(now, at))}
    </span>
  );
}

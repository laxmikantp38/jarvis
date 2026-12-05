import type { CSSProperties } from "react";
import { useMotion } from "../../lib/motion";

/**
 * A copy of the name (drawn from `data-text`, so it is not a second heading) laid exactly over the real one, clear except for a soft band of light that sweeps
 * across the letters every few seconds. The real text stays as it is; nothing renders with animations off.
 */
export function Shimmer({ className = "", style, text }: { className?: string; style?: CSSProperties; text: string }) {
  const on = useMotion();
  if (!on) return null;
  return (
    <div aria-hidden data-fx="shimmer" data-text={text} className={`fx-shimmer pointer-events-none ${className}`} style={style} />
  );
}

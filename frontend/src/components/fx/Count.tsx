import { useEffect, useRef, useState } from "react";
import { onFrame, useMotion } from "../../lib/motion";

export const COUNT_MS = 600;

/**
 * A number that counts to its new value when a live update changes it. First render, and every render
 * with animations off, shows the value itself.
 */
export function Count({ value, decimals = 0, format }: { value: number; decimals?: number; format?: (n: number) => string }) {
  const on = useMotion();
  const [shown, setShown] = useState(value);
  const from = useRef(value);
  useEffect(() => {
    if (!on || from.current === value) {
      from.current = value;
      setShown(value);
      return;
    }
    const start = from.current;
    from.current = value;
    let t0 = -1;
    const off = onFrame((now) => {
      if (t0 < 0) t0 = now;
      const p = Math.min(1, (now - t0) / COUNT_MS);
      setShown(start + (value - start) * (1 - (1 - p) ** 3));
      if (p >= 1) off();
    });
    return off;
  }, [value, on]);
  const text = format ? format(shown) : shown.toFixed(decimals);
  return <>{text}</>;
}

/** A path whose shape eases to a new one (CSS `d` transition). Plain `d` when animations are off. */
export function AnimPath({ d, ...rest }: { d: string } & Omit<React.SVGProps<SVGPathElement>, "d">) {
  const on = useMotion();
  if (!on || !d) return <path d={d} {...rest} />;
  return <path d={d} {...rest} style={{ ...rest.style, d: `path("${d}")`, transition: "d 600ms ease" } as React.CSSProperties} />;
}

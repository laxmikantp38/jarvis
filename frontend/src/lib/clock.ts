import { useEffect, useState } from "react";

/** Wall-clock time (ms) that keeps ticking from the server's own "now", so a clock card is never stale. */
export function useNow(start: string | undefined): number {
  const [now, setNow] = useState(() => (start ? Date.parse(start) : Date.now()) || Date.now());
  useEffect(() => {
    const base = (start ? Date.parse(start) : Date.now()) || Date.now();
    const loaded = Date.now();
    setNow(base);
    const timer = window.setInterval(() => setNow(base + (Date.now() - loaded)), 15_000);
    return () => window.clearInterval(timer);
  }, [start]);
  return now;
}

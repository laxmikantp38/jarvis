import { useEffect, useState } from "react";

const DESIGN_WIDTH = 1672;

/** The scale that fits the design's width to a narrower window. It never scales up: wide windows get the real width at 1x. */
export function useDesignZoom(on: boolean): number {
  const [zoom, setZoom] = useState(1);
  useEffect(() => {
    const read = () => setZoom(on && window.innerWidth >= 1100 ? Math.min(1, window.innerWidth / DESIGN_WIDTH) : 1);
    read();
    window.addEventListener("resize", read);
    return () => window.removeEventListener("resize", read);
  }, [on]);
  return zoom;
}

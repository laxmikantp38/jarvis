import { useEffect, useState } from "react";
import { DESIGN_W } from "../pages/office/seats";
import type { OfficeSpec } from "../pages/office/seats";

/** The footer's height in the design's pixels. */
export const FOOT = 84;
/** Below these the letters would be too small to read. */
const LEAST = { head: 0.75, foot: 0.8 };
const MOST = 1.15;

/** How large the header and the footer are in a window: the same on every page, so nothing moves between pages. */
export function frameOf(office: OfficeSpec, width: number, height: number) {
  const free = Math.min(width / DESIGN_W, height / 1080, MOST);
  const head = Math.max(LEAST.head, free);
  const foot = Math.max(LEAST.foot, free);
  return { head, foot, headPx: Math.round(office.header * head), footPx: Math.round(FOOT * foot) };
}

/** The window, and the page's width without a scroll bar. */
export function useWindow() {
  const read = () => ({ width: window.innerWidth, height: window.innerHeight, page: document.documentElement.clientWidth || window.innerWidth });
  const [size, setSize] = useState(read);
  useEffect(() => {
    const update = () => setSize((old) => {
      const now = read();
      return old.width === now.width && old.height === now.height && old.page === now.page ? old : now;
    });
    const watch = typeof ResizeObserver === "function" ? new ResizeObserver(update) : null; // a scroll bar comes or goes
    watch?.observe(document.documentElement);
    window.addEventListener("resize", update);
    return () => {
      watch?.disconnect();
      window.removeEventListener("resize", update);
    };
  }, []);
  return size;
}

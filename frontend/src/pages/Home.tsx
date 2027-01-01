import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useDesignZoom } from "../app/zoom";
import { useLive } from "../lib/live";
import { CommandCenter } from "./CommandCenter";
import { Office } from "./Office";
import { systemOf } from "./office/seats";

/** Laid out for the design's width; what is out of sight costs nothing. */
function Cards({ children }: { children: ReactNode }) {
  const zoom = useDesignZoom(true);
  return (
    <section aria-label="Overview" className="pl-[30px] pr-[22px] pt-[26px]" style={{ zoom: zoom === 1 ? undefined : zoom, paddingBottom: "calc(var(--foot, 0px) + 24px)", contentVisibility: "auto", containIntrinsicSize: "auto 1400px" }}>
      {children}
    </section>
  );
}

/** The first page. On Windows the office and the Command Center are one: the room, and under it the cards. */
export function Home() {
  const { overview } = useLive();
  if (systemOf(overview?.system) === "mac") return <CommandCenter />;
  return (
    <>
      <div style={{ contentVisibility: "auto", containIntrinsicSize: "auto 800px" }}><Office home /></div>
      <Cards><CommandCenter under /></Cards>
    </>
  );
}

/** The office's own address: on Windows it is Home; `?office=` shows either computer's room by itself. */
export function OfficePage() {
  const { overview } = useLive();
  const { search } = useLocation();
  const alone = new URLSearchParams(search).has("office") || systemOf(overview?.system) === "mac";
  if (!overview && !alone) return null; // which computer this is decides, and the address may carry a wish for Home
  if (!alone) return <Navigate to={`/${search}`} replace />;
  return <Office />;
}

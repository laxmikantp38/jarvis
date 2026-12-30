import { useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { CommandBar } from "../components/CommandBar";
import { ScreenGlow } from "../components/ScreenGlow";
import { usePace } from "../lib/pace";
import { useRest } from "../lib/rest";
import { useNow } from "../lib/clock";
import { ALL, useLive } from "../lib/live";
import { useBellCount } from "../lib/unread";
import { selectorOptions } from "../lib/workspaces";
import { OPEN_CHAT } from "../lib/talkTarget";
import { OFFICES, systemOf } from "../pages/office/seats";
import { AppFooter } from "./AppFooter";
import { AppHeader } from "./AppHeader";
import { ChromeContext } from "./chrome";
import { frameOf, useWindow } from "./frame";
import { sectionFor, subtitleFor } from "./sections";

function Icon({ d }: { d: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className="shrink-0">
      <path d={d} />
    </svg>
  );
}

function greetingWord(hour: number): string {
  if (hour < 12) return "Good Morning";
  if (hour < 17) return "Good Afternoon";
  return "Good Evening";
}

function DateTimeCard() {
  const { overview } = useLive();
  const at = new Date(useNow(overview?.now));
  const zone = overview?.zone;
  const date = at.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", year: "numeric", timeZone: zone });
  const time = at.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", hour12: true, timeZone: zone });
  return (
    <div className="hidden h-[52px] shrink-0 items-center gap-2 whitespace-nowrap rounded-2xl border border-cyan/40 bg-[#0b1a2e]/80 px-3 py-1 shadow-[0_0_14px_rgba(0,191,255,0.2)] lg:flex">
      <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#7fdcff" strokeWidth="1.6" strokeLinecap="round" aria-hidden className="hidden 2xl:block">
        <rect x="4" y="5" width="16" height="15" rx="2" /><path d="M4 10h16M8 3v4M16 3v4" />
      </svg>
      <span className="leading-tight">
        <span className="block text-xs text-ink-dim">{date}</span>
        <span className="block font-display text-lg font-bold">{time}</span>
      </span>
    </div>
  );
}

/** Under the header: where the owner is, and which workspace is shown. */
function PageBar({ home: onHome }: { home: boolean }) {
  const { overview, workspaces, project, setProject } = useLive();
  const options = selectorOptions(workspaces, overview?.projects);
  const { pathname } = useLocation();
  const section = sectionFor(pathname);
  const onSpace = pathname.match(/^\/w\/([^/]+)/)?.[1];
  const home = section?.path === "" && onHome;
  const title = onSpace ? (options.find((w) => w.key === onSpace)?.name ?? section?.label) : section?.label;
  const subtitle = onSpace ? "Workspace" : subtitleFor(pathname, overview?.owner ?? "");
  const owner = overview?.owner ?? "Owner";
  const hour = overview ? Number.parseInt(new Date(overview.now).toLocaleString("en-GB", { hour: "2-digit", hour12: false, timeZone: overview.zone }), 10) || 0 : 12;
  return (
    <div data-testid="pagebar" className={`relative z-20 flex h-[66px] items-center gap-2 px-3 2xl:gap-3 2xl:px-6 ${onHome ? "" : "border-b border-cyan/20"}`}>
      {home ? (
        <div className="min-w-0 flex-1">
          <h2 className="truncate font-display text-[19px] font-bold leading-tight 2xl:text-[24px]">{greetingWord(hour)}, {owner} <span aria-hidden>👋</span></h2>
          <p className="hidden truncate text-[14px] text-ink/85 min-[1800px]:block">Here&apos;s your complete business &amp; creator overview</p>
        </div>
      ) : (
        <>
          <div className="flex min-w-0 flex-1 items-center gap-3">
            {section && section.icon && <span className="hidden shrink-0 text-cyan 2xl:block"><Icon d={section.icon} /></span>}
            <div className="min-w-0">
              <h2 className="truncate font-display text-[17px] font-bold leading-tight 2xl:text-[23px]">{title ?? "Not found"}</h2>
              {subtitle && <p className="hidden truncate text-[13px] text-ink-dim min-[1800px]:block">{subtitle}</p>}
            </div>
          </div>
          <select
            value={project}
            onChange={(e) => setProject(e.target.value)}
            aria-label="Workspace"
            title={options.find((p) => p.key === project)?.name ?? "All Workspaces"}
            className="w-[8.25rem] shrink-0 rounded-xl border border-cyan/40 bg-[#0b1a2e] py-2.5 pl-1.5 pr-0 text-[13px] font-medium shadow-[0_0_14px_rgba(0,191,255,0.18)] 2xl:w-[11rem] 2xl:px-2 2xl:text-sm"
          >
            <option value={ALL}>All Workspaces</option>
            {options.map((p) => (
              <option key={p.key} value={p.key}>{p.name}</option>
            ))}
          </select>
        </>
      )}
      {home && <DateTimeCard />}
    </div>
  );
}

const DESIGN_WIDTH = 1672;

/** The scale that fits the design's width to a narrower window. It never scales up: wide windows get the real width at 1x. */
function useDesignZoom(on: boolean): number {
  const [zoom, setZoom] = useState(1);
  useEffect(() => {
    const read = () => setZoom(on && window.innerWidth >= 1100 ? Math.min(1, window.innerWidth / DESIGN_WIDTH) : 1);
    read();
    window.addEventListener("resize", read);
    return () => window.removeEventListener("resize", read);
  }, [on]);
  return zoom;
}

/** Lets the page's motion rest. Its own component, so the voice's level never redraws the shell. */
function RestKeeper() {
  useRest();
  usePace();
  return null;
}

export function Shell({ children }: { children: ReactNode }) {
  const { overview } = useLive();
  const bell = useBellCount();
  const barRef = useRef<HTMLDivElement>(null);
  const [chat, setChat] = useState(false);
  const [unread, setUnread] = useState(0);

  useEffect(() => {
    if (overview?.name) document.title = overview.name.toUpperCase();
  }, [overview?.name]);

  // "Message" on any page opens the bar; opening it puts the cursor there.
  useEffect(() => {
    const show = () => setChat(true);
    window.addEventListener(OPEN_CHAT, show);
    return () => window.removeEventListener(OPEN_CHAT, show);
  }, []);
  useEffect(() => {
    if (chat) barRef.current?.querySelector<HTMLElement>("input")?.focus();
  }, [chat]);

  // The header and the footer are the same on every page and never move; the page scrolls between them. The
  // Command Center is laid out for the design's 1672px width: narrower windows scale it down.
  const { pathname, search } = useLocation();
  useEffect(() => { document.documentElement.scrollTop = 0; }, [pathname]); // a page opens at its top
  const home = pathname === "/";
  const office = pathname === "/office";
  const zoom = useDesignZoom(home);
  const { width, height, page } = useWindow();
  const system = systemOf((office && new URLSearchParams(search).get("office")) || overview?.system);
  const look = OFFICES[system];
  const { head, foot, headPx, footPx } = frameOf(look, width, height);
  const chrome = useMemo(() => ({ chat, setChat, waiting: bell.total, unread, setUnread }), [chat, bell.total, unread]);
  const under = { paddingBottom: (footPx + (chat ? 100 : 24)) / zoom };
  return (
    <ChromeContext.Provider value={chrome}>
      <AppHeader office={look} system={system} scale={head} height={headPx} page={page} />
      <div style={{ paddingTop: headPx, "--head": `${headPx}px`, "--foot": `${footPx}px` } as CSSProperties}>
        <div style={{ "--zoom": zoom, zoom: zoom === 1 ? undefined : zoom } as CSSProperties}>
          {!office && <PageBar home={home} />}
          <main style={office ? undefined : under} className={home ? "w-full pl-[30px] pr-[22px] pt-[15px]" : office ? "w-full" : "w-full px-[clamp(16px,1.5vw,40px)] pt-5"}>{children}</main>
          <div ref={barRef} hidden={!chat}><CommandBar /></div>
          {!office && <ScreenGlow />}
          <RestKeeper />
        </div>
      </div>
      <AppFooter office={look} scale={foot} height={footPx} />
    </ChromeContext.Provider>
  );
}

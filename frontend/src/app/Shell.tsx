import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { CommandBar } from "../components/CommandBar";
import { OwnerMenu } from "../components/OwnerMenu";
import { ScreenGlow } from "../components/ScreenGlow";
import { usePace } from "../lib/pace";
import { useRest } from "../lib/rest";
import { StatusGroup } from "../components/status/StatusGroup";
import { CountBadge } from "../components/ui";
import { useNow } from "../lib/clock";
import { ALL, useLive } from "../lib/live";
import { MachineMeter } from "../components/MachineMeter";
import { useBellCount } from "../lib/unread";
import { colourOf, selectorOptions } from "../lib/workspaces";
import { ChromeContext } from "./chrome";
import { MODULE_NAV, SECTIONS, WORKSPACE_OVERVIEW, sectionFor, subtitleFor } from "./sections";
import type { Section } from "./sections";

function Icon({ d }: { d: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className="shrink-0">
      <path d={d} />
    </svg>
  );
}

/** The assistant mark: a hexagon ring around a lit core. */
function Mark({ size = 44 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" aria-hidden className="shrink-0 drop-shadow-[0_0_8px_rgba(0,191,255,0.8)]">
      <circle cx="24" cy="24" r="22" fill="#0b1a2e" stroke="#00BFFF" strokeOpacity=".7" strokeWidth="1.5" />
      <polygon points="24,9 37,16.5 37,31.5 24,39 11,31.5 11,16.5" fill="none" stroke="#00BFFF" strokeWidth="2" />
      <polygon points="24,16 31,20 31,28 24,32 17,28 17,20" fill="#00BFFF" fillOpacity=".25" stroke="#7fdcff" strokeWidth="1" />
      <circle cx="24" cy="24" r="3.5" fill="#f5fdff" />
    </svg>
  );
}

/** Menu order from designs 07 and 08; "Workspaces" is a group between Virtual Office and Projects. */
const NAV_BEFORE = ["", "office"];
const NAV_AFTER = ["projects", "team", "tasks", "social", "chiku", "creator", "content", "calendar", "dev", "desktop", "reports", "activity", "ai", "alarms", "automations", "notifications", "settings"];
/** The workspace tile colours of design 07. */
const TILE: Record<string, string> = { ghumr: "#E8445A", bazaar: "#F58A1F", railzy: "#19B5C8", etu: "#8A5CF6" };
const NAV_LABEL: Record<string, string> = { office: "Virtual Office (3D)", team: "AI Team" };

function NavItem({ s, close, badge = 0, label, roomy = false }: { s: Section; close: () => void; badge?: number; label?: string; roomy?: boolean }) {
  return (
    <NavLink
      to={`/${s.path}`}
      end={s.path === ""}
      onClick={close}
      title={label ?? s.label}
      className={({ isActive }) =>
        `flex items-center gap-3 rounded-xl border border-transparent px-3 ${roomy ? "py-[6px]" : "py-[5px]"} text-[14px] tracking-[-0.01em] font-medium ${isActive ? "nav-active" : "text-ink/85 hover:bg-white/5 hover:text-white"}`
      }
    >
      <Icon d={s.icon} />
      <span className="min-w-0 flex-1 truncate">{label ?? s.label}</span>
      {s.path === "notifications" && <CountBadge n={badge} />}
    </NavLink>
  );
}

/** "<name> Online / v<version>" with a glowing dot, from the overview and the settings summary. */
function Online() {
  const { overview, version } = useLive();
  const online = Boolean(overview?.online);
  return (
    <div className="glass mx-3.5 mb-[23px] mt-2 flex h-[66px] items-center gap-3 px-3.5">
      <span className={`h-3 w-3 shrink-0 rounded-full ${online ? "fx-live bg-ok shadow-[0_0_12px_3px_rgba(32,217,138,0.8)]" : "bg-warn"}`} />
      <p className="min-w-0 text-sm font-semibold leading-tight">
        <span className="block truncate">{overview?.name ?? ""} {online ? "Online" : "Offline"}</span>
        {version && <span className="block text-xs font-medium text-ink-dim">v{version}</span>}
      </p>
    </div>
  );
}

function Menu({
  open,
  close,
  navRef,
  badge,
}: {
  badge: number;
  open: boolean;
  close: () => void;
  navRef: React.RefObject<HTMLElement>;
}) {
  const { overview, workspaces } = useLive();
  const [grouped, setGrouped] = useState(true);
  const name = overview?.name ?? "";
  const spaces = selectorOptions(workspaces, overview?.projects);
  const find = (path: string): Section | undefined => [...SECTIONS, ...MODULE_NAV].find((s) => s.path === path);
  const item = (path: string) => {
    const s = find(path);
    return s ? (
      <li key={path}>
        <NavItem s={s} close={close} badge={badge} label={NAV_LABEL[path]} roomy={NAV_BEFORE.includes(path)} />
      </li>
    ) : null;
  };
  return (
    <>
      {open && <div className="fixed inset-0 z-30 bg-black/60" onClick={close} aria-hidden />}
      <nav
        id="sections"
        ref={navRef}
        aria-label="Sections"
        aria-hidden={!open}
        className={`fixed left-0 top-0 z-40 flex h-[calc(100vh/var(--zoom,1))] w-72 flex-col border-r border-cyan/25 bg-[#061120] shadow-[0_0_30px_rgba(0,191,255,0.12)] transition-[transform,visibility] duration-200 ${open ? "visible translate-x-0" : "invisible -translate-x-full"}`}
      >
        <div className="flex h-[86px] shrink-0 items-center gap-3 px-4">
          <Mark size={52} />
          <span className="min-w-0 leading-tight">
            <span className="block truncate font-display text-[26px] font-extrabold tracking-wide">{name.toUpperCase()}</span>
            <span className="block text-xs text-ink-dim">{[overview?.company?.name.toUpperCase(), overview?.company?.tagline].filter(Boolean).join(" ") || "AI Virtual Company"}</span>
          </span>
        </div>
        <ul className="scroll min-h-0 flex-1 space-y-px overflow-y-auto px-3 py-1">
          {NAV_BEFORE.map(item)}
          <li>
            <div className="flex items-center gap-1">
              <NavLink
                to="/workspaces"
                onClick={close}
                aria-label="Workspace Overview"
                title="Workspaces"
                className={({ isActive }) =>
                  `flex min-w-0 flex-1 items-center gap-3 rounded-xl border border-transparent px-3.5 py-[6px] text-[15px] font-medium ${isActive ? "nav-active" : "text-ink/85 hover:bg-white/5 hover:text-white"}`
                }
              >
                <Icon d={WORKSPACE_OVERVIEW.icon} />
                <span className="min-w-0 flex-1 truncate">Workspaces</span>
              </NavLink>
              <button
                type="button"
                onClick={() => setGrouped((g) => !g)}
                aria-label={grouped ? "Collapse workspaces" : "Expand workspaces"}
                aria-expanded={grouped}
                className="grid h-8 w-8 place-items-center rounded-lg text-ink-dim hover:text-ink"
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" className={grouped ? "" : "-rotate-90"} aria-hidden><path d="M6 9l6 6 6-6" /></svg>
              </button>
            </div>
            {grouped && (
              <ul className="space-y-px pl-4">
                {spaces.map((w) => {
                  const colour = TILE[w.key] ?? colourOf(w.key);
                  const letter = w.name.replace(/^GHUMR\s+/, "").slice(0, 1).toUpperCase();
                  return (
                    <li key={w.key}>
                      <NavLink
                        to={`/w/${w.key}`}
                        onClick={close}
                        title={w.name}
                        className={({ isActive }) =>
                          `flex items-center gap-3 rounded-xl border border-transparent px-3 py-[3px] text-[13px] tracking-[-0.01em] font-medium ${isActive ? "nav-active" : "text-ink/85 hover:bg-white/5 hover:text-white"}`
                        }
                      >
                        <span aria-hidden className="grid h-6 w-6 shrink-0 place-items-center rounded-md text-[12px] font-bold text-white" style={{ background: colour }}>
                          {letter}
                        </span>
                        <span className="min-w-0 flex-1 truncate">{w.name}</span>
                      </NavLink>
                    </li>
                  );
                })}
              </ul>
            )}
          </li>
          {NAV_AFTER.map(item)}
        </ul>
        <div className="shrink-0"><Online /></div>
      </nav>
    </>
  );
}

function Bell({ badge }: { badge: number }) {
  return (
    <Link to="/approvals" title="Waiting on you" aria-label={`${badge} waiting on you`} className="relative grid h-10 w-10 shrink-0 place-items-center rounded-full text-ink hover:text-cyan">
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        <path d="M6 17V11a6 6 0 1112 0v6l2 2H4zM10 21h4" />
      </svg>
      {badge > 0 && <span className="absolute -right-1 -top-1"><CountBadge n={badge} /></span>}
    </Link>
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

function TopBar({
  home: onHome,
  onMenu,
  menuOpen,
  menuRef,
  badge,
}: {
  home: boolean;
  badge: number;
  onMenu: () => void;
  menuOpen: boolean;
  menuRef: React.RefObject<HTMLButtonElement>;
}) {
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
    <header data-testid="topbar" className={`sticky top-0 z-20 flex h-[80px] items-center gap-2 px-3 2xl:gap-3 2xl:px-6 ${onHome ? "" : "border-b border-cyan/20 bg-[#071321]/85 backdrop-blur"}`}>
      <button
        ref={menuRef}
        className="flex h-[46px] shrink-0 items-center gap-2 rounded-xl border border-cyan/40 bg-[#0b1a2e]/80 pl-1.5 pr-3 shadow-[0_0_14px_rgba(0,191,255,0.18)] hover:bg-cyan/15"
        onClick={onMenu}
        aria-label="Open menu"
        title="All pages"
        aria-expanded={menuOpen}
        aria-controls="sections"
      >
        <Mark size={34} />
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden><path d="M4 7h16M4 12h16M4 17h16" /></svg>
      </button>
      {home ? (
        <div className="min-w-0 flex-1">
          <h1 className="truncate font-display text-[19px] font-bold leading-tight 2xl:text-[24px]">{greetingWord(hour)}, {owner} <span aria-hidden>👋</span></h1>
          <p className="hidden truncate text-[14px] text-ink/85 min-[1800px]:block">Here&apos;s your complete business &amp; creator overview</p>
        </div>
      ) : (
        <>
          <div className="flex min-w-0 flex-1 items-center gap-3">
            {section && section.icon && <span className="hidden shrink-0 text-cyan 2xl:block"><Icon d={section.icon} /></span>}
            <div className="min-w-0">
              <h1 className="truncate font-display text-[17px] font-bold leading-tight 2xl:text-[23px]">{title ?? "Not found"}</h1>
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
      <StatusGroup />
      <MachineMeter />
      <Bell badge={badge} />
      <OwnerMenu />
    </header>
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
  const [open, setOpen] = useState(false);
  const { overview } = useLive();
  const bell = useBellCount();
  const menuRef = useRef<HTMLButtonElement>(null);
  const navRef = useRef<HTMLElement>(null);

  // The drawer: Escape closes it, focus moves into it on open and back to the button on close.
  useEffect(() => {
    if (!open) return;
    navRef.current?.querySelector("a")?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        menuRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  useEffect(() => {
    if (overview?.name) document.title = overview.name.toUpperCase();
  }, [overview?.name]);

  // The Command Center is laid out for the design's 1672px width: narrower windows scale it down, wider ones
  // simply get more room. The Virtual Office is a design of its own: it draws its own top and bottom, and the
  // message bar comes when it is asked for.
  const { pathname } = useLocation();
  const home = pathname === "/";
  const office = pathname === "/office";
  const zoom = useDesignZoom(home);
  const [chat, setChat] = useState(false);
  const chrome = useMemo(() => ({ openMenu: () => setOpen(true), menuOpen: open, chat, setChat, waiting: bell.total }), [open, chat, bell.total]);
  return (
    <ChromeContext.Provider value={chrome}>
      <div style={{ "--zoom": zoom, zoom: zoom === 1 ? undefined : zoom } as React.CSSProperties}>
        <Menu badge={bell.total} open={open} close={() => setOpen(false)} navRef={navRef} />
        <div className="min-h-screen">
          {!office && <TopBar home={home} badge={bell.total} onMenu={() => setOpen(true)} menuOpen={open} menuRef={menuRef} />}
          <main className={home ? "w-full pb-36 pl-[30px] pr-[22px] pt-[15px]" : office ? "w-full" : "w-full px-[clamp(16px,1.5vw,40px)] pb-36 pt-5"}>{children}</main>
        </div>
        <div hidden={office && !chat}><CommandBar /></div>
        {!office && <ScreenGlow />}
        <RestKeeper />
      </div>
    </ChromeContext.Provider>
  );
}

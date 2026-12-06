import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { CommandBar } from "../components/CommandBar";
import { HandsFree } from "../components/HandsFree";
import { PowerSwitch } from "../components/PowerSwitch";
import { ScreenGlow } from "../components/ScreenGlow";
import { StatusPill } from "../components/StatusPill";
import { CountBadge } from "../components/ui";
import { useNow } from "../lib/clock";
import { systemHealth } from "../lib/health";
import { ALL, useLive } from "../lib/live";
import { MachineMeter } from "../components/MachineMeter";
import { useBellCount } from "../lib/unread";
import { colourOf, selectorOptions } from "../lib/workspaces";
import { MODULE_NAV, SECTIONS, WORKSPACE_OVERVIEW, sectionFor, subtitleFor } from "./sections";
import type { Section } from "./sections";

const COLLAPSE_KEY = "ui.sidebar.collapsed";

function remembered(): boolean {
  try {
    return window.localStorage.getItem(COLLAPSE_KEY) === "1";
  } catch {
    return false;
  }
}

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

/** Sidebar order from designs 07 and 08; "Workspaces" is a group between Virtual Office and Projects. */
const NAV_BEFORE = ["", "office"];
const NAV_AFTER = ["projects", "team", "tasks", "social", "creator", "content", "calendar", "dev", "reports", "activity", "ai", "alarms", "automations", "notifications", "settings"];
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
      <span className="side-text min-w-0 flex-1 truncate">{label ?? s.label}</span>
      {s.path === "notifications" && <span className="side-text"><CountBadge n={badge} /></span>}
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
      <p className="side-text min-w-0 text-sm font-semibold leading-tight">
        <span className="block truncate">{overview?.name ?? ""} {online ? "Online" : "Offline"}</span>
        {version && <span className="block text-xs font-medium text-ink-dim">v{version}</span>}
      </p>
    </div>
  );
}

function Sidebar({
  collapsed,
  open,
  close,
  navRef,
  badge,
}: {
  badge: number;
  collapsed: boolean;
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
      {open && <div className="fixed inset-0 z-30 bg-black/60 md:hidden" onClick={close} aria-hidden />}
      <nav
        id="sections"
        ref={navRef}
        aria-label="Sections"
        className={`fixed inset-y-0 left-0 z-40 flex w-72 flex-col md:w-[var(--side)] border-r border-cyan/25 bg-[#061120]/95 shadow-[0_0_30px_rgba(0,191,255,0.12)] backdrop-blur transition-transform md:translate-x-0 ${open ? "translate-x-0" : "-translate-x-full"} ${collapsed ? "side-collapsed" : ""}`}
      >
        <div className="flex h-[86px] shrink-0 items-center gap-3 px-4">
          <Mark size={52} />
          <span className="side-text min-w-0 leading-tight">
            <span className="block truncate font-display text-[26px] font-extrabold tracking-wide">{name.toUpperCase()}</span>
            <span className="block text-xs text-ink-dim">AI Virtual Company</span>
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
                <span className="side-text min-w-0 flex-1 truncate">Workspaces</span>
              </NavLink>
              <button
                type="button"
                onClick={() => setGrouped((g) => !g)}
                aria-label={grouped ? "Collapse workspaces" : "Expand workspaces"}
                aria-expanded={grouped}
                className="side-text grid h-8 w-8 place-items-center rounded-lg text-ink-dim hover:text-ink"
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
                        <span className="side-text min-w-0 flex-1 truncate">{w.name}</span>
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
    <Link to="/approvals" title="Waiting on you" aria-label={`${badge} waiting on you`} className="relative grid h-10 w-10 place-items-center rounded-full text-ink hover:text-cyan">
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        <path d="M6 17V11a6 6 0 1112 0v6l2 2H4zM10 21h4" />
      </svg>
      {badge > 0 && <span className="absolute -right-1 -top-1"><CountBadge n={badge} /></span>}
    </Link>
  );
}

/** The owner's picture from the design; initials if it cannot load. */
function OwnerPhoto({ owner }: { owner: string }) {
  const [broken, setBroken] = useState(false);
  if (!broken) {
    return <img src="/assets/studio/design/owner.webp" alt="" onError={() => setBroken(true)} className="h-11 w-11 rounded-full object-cover ring-2 ring-white/80" />;
  }
  return (
    <span className="grid h-11 w-11 place-items-center rounded-full font-display text-sm font-bold text-white" style={{ background: "radial-gradient(circle at 30% 25%, #00BFFF, #895CFF 80%)", boxShadow: "0 0 0 2px #00BFFF88, 0 0 14px #00BFFF55" }}>
      {owner.slice(0, 1).toUpperCase()}
    </span>
  );
}

function Owner() {
  const { overview } = useLive();
  const owner = overview?.owner ?? "Owner";
  return (
    <div className="hidden items-center gap-3 rounded-2xl border border-cyan/30 bg-[#0b1a2e]/80 py-1.5 pl-2 pr-3 shadow-[0_0_14px_rgba(0,191,255,0.15)] md:flex">
      <OwnerPhoto owner={owner} />
      <span className="leading-tight">
        <span className="block text-sm font-semibold">{owner}</span>
        <span className="block text-xs text-ink-dim">Owner</span>
      </span>
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" className="text-ink-dim" aria-hidden><path d="M6 9l6 6 6-6" /></svg>
    </div>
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
    <div className="hidden items-center gap-3 rounded-2xl border border-cyan/40 bg-[#0b1a2e]/80 px-4 py-1.5 shadow-[0_0_14px_rgba(0,191,255,0.2)] lg:flex">
      <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="#7fdcff" strokeWidth="1.6" strokeLinecap="round" aria-hidden>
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
  onCollapse,
  menuOpen,
  collapsed,
  menuRef,
  badge,
}: {
  home: boolean;
  badge: number;
  onMenu: () => void;
  onCollapse: () => void;
  menuOpen: boolean;
  collapsed: boolean;
  menuRef: React.RefObject<HTMLButtonElement>;
}) {
  const { overview, workspaces, connected, error, checks, project, setProject } = useLive();
  const options = selectorOptions(workspaces, overview?.projects);
  const { pathname } = useLocation();
  const section = sectionFor(pathname);
  const onSpace = pathname.match(/^\/w\/([^/]+)/)?.[1];
  const home = section?.path === "" && onHome;
  const title = onSpace ? (options.find((w) => w.key === onSpace)?.name ?? section?.label) : section?.label;
  const subtitle = onSpace ? "Workspace" : subtitleFor(pathname, overview?.owner ?? "");
  const owner = overview?.owner ?? "Owner";
  const health = systemHealth({ online: Boolean(overview?.online), connected, error, checks });
  const paused = Boolean(overview?.paused);
  const hour = overview ? Number.parseInt(new Date(overview.now).toLocaleString("en-GB", { hour: "2-digit", hour12: false, timeZone: overview.zone }), 10) || 0 : 12;
  return (
    <header className={`sticky top-0 z-20 flex h-[80px] items-center gap-3 px-6 ${onHome ? "md:pl-[45px]" : "border-b border-cyan/20 bg-[#071321]/85 backdrop-blur"}`}>
      <button
        ref={menuRef}
        className="rounded-lg border border-white/10 px-2.5 py-1.5 md:hidden"
        onClick={onMenu}
        aria-label="Open menu"
        aria-expanded={menuOpen}
        aria-controls="sections"
      >
        ☰
      </button>
      <button
        className={`hidden rounded-lg border border-white/10 px-2.5 py-1.5 text-ink-dim hover:text-ink ${onHome ? "" : "md:block"}`}
        onClick={onCollapse}
        aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
        aria-expanded={!collapsed}
        aria-controls="sections"
      >
        ☰
      </button>
      {home ? (
        <div className="min-w-0">
          <h1 className="truncate font-display text-[24px] font-bold leading-tight">{greetingWord(hour)}, {owner} <span aria-hidden>👋</span></h1>
          <p className="truncate text-[14px] text-ink/85">Here&apos;s your complete business &amp; creator overview</p>
        </div>
      ) : (
        <div className="flex min-w-0 items-center gap-3">
          {section && section.icon && <span className="text-cyan"><Icon d={section.icon} /></span>}
          <h1 className="truncate font-display text-[26px] font-bold leading-tight">{title ?? "Not found"}</h1>
          {subtitle && <span className="hidden items-center gap-3 text-ink-dim lg:flex"><span aria-hidden>›</span><span className="truncate text-[15px]">{subtitle}</span></span>}
        </div>
      )}
      <div className="ml-auto flex items-center gap-3 sm:gap-4">
        {home ? (
          <DateTimeCard />
        ) : (
          <>
            <select
              value={project}
              onChange={(e) => setProject(e.target.value)}
              aria-label="Workspace"
              className="max-w-[9.5rem] rounded-xl border border-cyan/40 bg-[#0b1a2e] px-3 py-2.5 text-sm font-medium shadow-[0_0_14px_rgba(0,191,255,0.18)] sm:min-w-[12rem] sm:max-w-none"
            >
              <option value={ALL}>All Workspaces</option>
              {options.map((p) => (
                <option key={p.key} value={p.key}>{p.name}</option>
              ))}
            </select>
            <StatusPill healthy={health.healthy} paused={paused} passed={health.passed} total={health.total} />
          </>
        )}
        <PowerSwitch />
        <HandsFree />
        <MachineMeter />
        <Bell badge={badge} />
        <Owner />
      </div>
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

export function Shell({ children }: { children: ReactNode }) {
  const [collapsed, setCollapsed] = useState(remembered);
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
    if (overview?.name) document.title = overview.name;
  }, [overview?.name]);

  const collapse = () =>
    setCollapsed((c) => {
      try {
        window.localStorage.setItem(COLLAPSE_KEY, c ? "0" : "1");
      } catch {
        /* ignore */
      }
      return !c;
    });

  // The Command Center and the Virtual Office are laid out for the design's 1672px width: narrower windows scale them down,
  // wider ones simply get more room. The sidebar, top bar and command bar are the same size on every page.
  const { pathname } = useLocation();
  const home = pathname === "/";
  const office = pathname === "/office";
  const zoom = useDesignZoom(home || office);
  const side = collapsed ? "5rem" : "255px";
  return (
    <div style={{ "--side": side, "--zoom": zoom, zoom: zoom === 1 ? undefined : zoom } as React.CSSProperties}>
      <Sidebar badge={bell.total} collapsed={collapsed} open={open} close={() => setOpen(false)} navRef={navRef} />
      <div className="min-h-screen md:pl-[var(--side)]">
        <TopBar home={home} badge={bell.total} onMenu={() => setOpen(true)} onCollapse={collapse} menuOpen={open} collapsed={collapsed} menuRef={menuRef} />
        <main className={home ? "w-full pb-36 pl-[30px] pr-[22px] pt-[15px]" : office ? "w-full pb-24" : "w-full px-[clamp(16px,1.5vw,40px)] pb-36 pt-5"}>{children}</main>
      </div>
      <CommandBar />
      <ScreenGlow />
    </div>
  );
}

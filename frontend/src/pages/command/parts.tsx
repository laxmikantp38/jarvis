import { useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Brand } from "../../components/Brand";
import { Count } from "../../components/fx/Count";
import { HeroFx } from "../../components/fx/HeroFx";
import { Shimmer } from "../../components/fx/Shimmer";
import { Skeleton } from "../../components/Skeleton";
import { StatusChip } from "../../components/ui";
import { failing } from "../../lib/health";
import type { HealthReport } from "../../lib/health";
import type { SiteCheck } from "../../lib/live";
import { progressOf } from "../../lib/spaces";
import type { Space } from "../../lib/spaces";
import type { Overview } from "../../lib/types";

export const ICON = {
  layers: "M12 3l9 5-9 5-9-5zM3 13l9 5 9-5M3 17l9 5 9-5",
  check: "M9 12l2 2 4-4M12 21a9 9 0 100-18 9 9 0 000 18z",
  progress: "M12 7v5l3 2M12 21a9 9 0 100-18 9 9 0 000 18z",
  clock: "M12 7v5l3 2M12 21a9 9 0 100-18 9 9 0 000 18z",
  people: "M16 11a4 4 0 10-8 0 4 4 0 008 0zM4 21c0-4 4-6 8-6s8 2 8 6",
  bars: "M5 20V10M12 20V4M19 20v-7",
  chip: "M9 9h6v6H9zM4 9h2M4 15h2M18 9h2M18 15h2M9 4v2M15 4v2M9 18v2M15 18v2",
  bolt: "M13 3L5 14h6l-1 7 8-11h-6z",
  play: "M4 5h16v14H4zM10 9l5 3-5 3z",
  code: "M8 8l-5 4 5 4M16 8l5 4-5 4M14 5l-4 14",
  shield: "M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6z",
  mega: "M4 10v4h3l7 4V6L7 10zM17 9a4 4 0 010 6",
  camera: "M4 8h4l2-3h4l2 3h4v11H4zM12 17a3.5 3.5 0 100-7 3.5 3.5 0 000 7z",
  briefcase: "M4 8h16v11H4zM9 8V5h6v3M4 13h16",
  plus: "M12 5v14M5 12h14",
  globe: "M12 21a9 9 0 100-18 9 9 0 000 18zM3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18",
  sparkle: "M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2zM19 4v3M17.5 5.5h3",
  bell: "M6 17V11a6 6 0 1112 0v6l2 2H4zM10 21h4",
  chevron: "M9 6l6 6-6 6",
};

export function Svg({ d, size = 22, className = "" }: { d: string; size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className={`shrink-0 ${className}`} aria-hidden>
      <path d={d} />
    </svg>
  );
}

/** A coloured KPI tile of design 07: a glowing icon, the number, the label. */
export function Tile({ icon, tone, value, label, hint, to, loading = false, children }: {
  icon: string; tone: string; value: ReactNode; label: string; hint?: ReactNode; to?: string; loading?: boolean; children?: ReactNode;
}) {
  const body = (
    <>
      <span style={{ color: tone, filter: `drop-shadow(0 0 6px ${tone})` }}><Svg d={icon} size={24} /></span>
      <span className="mt-0.5 font-display text-[25px] font-extrabold leading-none">{loading ? <Skeleton className="mx-auto h-[25px] w-10" /> : value}</span>
      <span className="mt-1 text-[10.5px] leading-tight text-ink/85">{label}</span>
      {hint && <span className="text-[9.5px] leading-tight text-ink-dim">{hint}</span>}
      {children}
    </>
  );
  const box = "glass lift flex h-[95px] min-w-0 flex-col items-center justify-center px-0.5 py-1 text-center";
  const style = { borderColor: tone, background: `linear-gradient(165deg, ${tone}4d, ${tone}14 65%, transparent), #0a1a2e`, boxShadow: `0 0 22px ${tone}66, inset 0 0 26px ${tone}26` };
  return to ? (
    <Link to={to} style={style} className={box}>{body}</Link>
  ) : (
    <div style={style} className={box}>{body}</div>
  );
}

/**
 * The System Health tile: the share of the service's own checks that pass (from /api/health). A click or
 * hover lists the checks that do not, and shows this machine's CPU, memory and disk.
 */
export function HealthTile({ percent, machine, report = null }: { percent: number | null; machine: Overview["machine"]; report?: HealthReport | null }) {
  const [open, setOpen] = useState(false);
  const rows: [string, number][] = [["CPU", machine.cpu], ["RAM", machine.memory], ["Disk", machine.disk]];
  const shown = report ? report.percent : percent;
  const problems = report ? failing(report) : [];
  return (
    <div className="relative min-w-0" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-label="System Health, show this machine" className="block w-full text-left">
        <Tile icon={ICON.bars} tone="#20D98A" value={shown === null ? "—" : <><Count value={shown} />%</>} label="System Health" />
      </button>
      {open && (
        <div role="dialog" aria-label="This machine" className="absolute right-0 top-[100px] z-30 w-56 rounded-2xl border border-cyan/40 bg-[#0b1a2e] p-3 shadow-[0_0_24px_rgba(0,191,255,0.3)]">
          {report && (
            <div className="mb-3 border-b border-white/10 pb-2.5">
              <p className="mb-1.5 text-xs font-semibold text-ink-dim">
                {problems.length === 0 ? `All ${report.total} checks passing` : `${report.passed} of ${report.total} checks passing`}
                {report.paused && " (paused)"}
              </p>
              {problems.map((c) => (
                <p key={c.key} className="mb-1 text-xs last:mb-0">
                  <span className={`font-semibold ${c.status === "fail" ? "text-bad" : "text-warn"}`}>{c.label}</span>
                  <span className="block text-ink-dim">{c.reason}</span>
                </p>
              ))}
            </div>
          )}
          <p className="mb-2 text-xs font-semibold text-ink-dim">This machine</p>
          {rows.map(([l, v]) => (
            <div key={l} className="mb-1.5 flex items-center gap-2 text-xs last:mb-0">
              <span className="w-8 text-ink-dim">{l}</span>
              <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/10" role="progressbar" aria-label={l} aria-valuenow={Math.round(v)} aria-valuemin={0} aria-valuemax={100}>
                <div className="h-full rounded-full" style={{ width: `${Math.min(100, v)}%`, background: v > 85 ? "#FF4D5E" : "#00BFFF" }} />
              </div>
              <span className="w-9 text-right font-semibold">{Math.round(v)}%</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** A tile for something that is not connected yet: a dash and a Connect link, never a made-up number. */
export function NotConnected({ icon, tone, label }: { icon: string; tone: string; label: string }) {
  return (
    <Tile icon={icon} tone={tone} value="—" label={label} hint={<Link to="/settings" className="text-cyan underline hover:brightness-125">Connect</Link>} />
  );
}

const PLATFORM_PILLS: [string, string][] = [
  ["Plan", "/tasks"], ["Create", "/content"], ["Execute", "/tasks"], ["Monitor", "/office"], ["Grow", "/reports"],
];
const PILL_ICON: Record<string, string> = {
  Plan: "M5 4h14v16H5zM9 9h6M9 13h6", Create: "M4 20l4-1 11-11-3-3L5 16zM14 6l3 3",
  Execute: "M12 21a9 9 0 100-18 9 9 0 000 18zM10 9l5 3-5 3z", Monitor: "M12 21a9 9 0 100-18 9 9 0 000 18zM12 7v5l3 2",
  Grow: "M4 18l6-6 4 4 6-8M15 8h5v5",
};

const FADE = "radial-gradient(ellipse 52% 54% at 50% 48%, #000 62%, transparent 100%)";
const HERO_FADE = { maskImage: FADE, WebkitMaskImage: FADE } as const;

/** The hero of design 07: the original core on a glowing platform over a faint dotted globe. */
export function Hero({ data }: { data: Overview }) {
  return (
    <div className="relative z-10 -mb-[32px] -mt-[55px] flex h-[432px] justify-center self-start">
      {/* The art is the design's own crops; every word on it is live text from the data. */}
      <div className="relative h-full max-w-full [container-type:inline-size]" style={{ aspectRatio: "380 / 432" }}>
        {/* Feathered so the crops melt into the page instead of showing their rectangle. */}
        <div className="absolute inset-0" style={HERO_FADE}>
          <img src="/assets/studio/design/hero-globe.webp" alt="" className="absolute left-0 top-0 h-[62.5%] w-full" />
          <img src="/assets/studio/design/hero-platform.webp" alt="" className="absolute left-0 top-[62.5%] h-[37.5%] w-full" />
          <HeroFx />
        </div>
        <h2 className="absolute inset-x-0 top-[40%] text-center font-display text-[13.4cqw] font-extrabold leading-none tracking-wide text-white [text-shadow:0_0_22px_rgba(0,191,255,0.9)]">{data.name.toUpperCase()}</h2>
        <Shimmer className="absolute inset-x-0 top-[40%] text-center font-display text-[13.4cqw] font-extrabold leading-none tracking-wide" text={data.name.toUpperCase()} />
        <p className="absolute inset-x-0 top-[53.2%] text-center text-[5.1cqw] font-semibold leading-none text-white">AI Operations Manager</p>
        <nav aria-label="Workflow" className="absolute left-[1%] top-[64%] flex h-[9.4%] w-[98%] items-center justify-around rounded-[3cqw] border-2 border-cyan/70 bg-[#071a30]/90 px-[1cqw] text-[3.3cqw] shadow-[0_0_22px_rgba(0,191,255,0.55),inset_0_0_14px_rgba(0,191,255,0.25)]">
          {PLATFORM_PILLS.map(([label, to]) => (
            <Link key={label} to={to} className="flex items-center gap-[1cqw] rounded-full px-[1.2cqw] py-[0.6cqw] hover:bg-cyan/15">
              <Svg d={PILL_ICON[label]} size={15} className="text-cyan" />{label}
            </Link>
          ))}
        </nav>
      </div>
    </div>
  );
}

function domain(site: string): string {
  return site.replace(/^https?:\/\//, "").replace(/\/$/, "");
}

/** A workspace row of "Business Operations": image, domain, health chip, progress and a chevron link. */
export function OpsRow({ s, check }: { s: Space; check?: SiteCheck }) {
  const done = progressOf(s);
  return (
    <Link to={`/w/${s.key}`} className="flex h-[48px] items-center gap-2.5 rounded-xl border border-cyan/25 bg-gradient-to-r from-[#0d2a46]/80 to-[#0a1b2e]/80 px-2 shadow-[inset_0_0_16px_rgba(0,191,255,0.08)] hover:border-cyan/60 hover:shadow-[0_0_16px_rgba(0,191,255,0.3)]">
      <Brand space={s.key} name={s.name} size={38} />
      <div className="min-w-0 flex-1">
        <div className="flex items-center justify-between gap-2">
          <p className="truncate font-display text-[13.5px] font-bold leading-tight" title={s.name}>{s.name}</p>
          {check && <StatusChip tone={check.ok ? "ok" : "bad"}>{check.ok ? "Healthy" : "Down"}</StatusChip>}
        </div>
        <div className="flex items-center gap-2">
          <p className="w-[74px] shrink-0 truncate text-[11px] leading-tight text-ink-dim" title={domain(s.site)}>{domain(s.site)}</p>
          <div className="h-[5px] flex-1 overflow-hidden rounded-full bg-white/10" role="progressbar" aria-label={`${s.name} progress`} aria-valuenow={done} aria-valuemin={0} aria-valuemax={100}>
            <div className="h-full rounded-full bg-gradient-to-r from-[#00BFFF] to-[#7fe9ff] shadow-[0_0_8px_rgba(0,191,255,0.9)]" style={{ width: `${done}%` }} />
          </div>
          <span className="w-9 text-right text-[12px] font-semibold leading-none">{done}%</span>
        </div>
      </div>
      <Svg d={ICON.chevron} size={15} className="text-ink-dim" />
    </Link>
  );
}

/** The creator workspace card body: image, YouTube handle, status, progress and a chevron. */
export function CreatorRow({ s, check }: { s: Space; check?: SiteCheck }) {
  const done = progressOf(s);
  const yt = s.social.find((a) => a.platform === "youtube");
  return (
    <Link to={`/w/${s.key}`} className="flex items-center gap-3 rounded-xl border border-cyan/25 bg-gradient-to-r from-[#0d2a46]/80 to-[#0a1b2e]/80 p-2 shadow-[inset_0_0_16px_rgba(0,191,255,0.08)] hover:border-cyan/60 hover:shadow-[0_0_16px_rgba(0,191,255,0.3)]">
      <Brand space={s.key} name={s.name} size={100} />
      <div className="min-w-0 flex-1">
        <div className="flex items-start justify-between gap-2">
          <p className="font-display text-[16px] font-bold leading-tight">{s.name}</p>
          {check && <StatusChip tone={check.ok ? "ok" : "bad"}>{check.ok ? "Healthy" : "Down"}</StatusChip>}
        </div>
        {yt && <p className="mt-1 text-sm text-ink-dim">{yt.handle}</p>}
        {yt && !yt.connected && <p className="text-[11px] text-ink-dim">YouTube not connected</p>}
        <div className="mt-2 flex items-center gap-3">
          <div className="h-2 flex-1 overflow-hidden rounded-full bg-white/10" role="progressbar" aria-label={`${s.name} progress`} aria-valuenow={done} aria-valuemin={0} aria-valuemax={100}>
            <div className="h-full rounded-full bg-gradient-to-r from-[#20D98A] to-[#00BFFF] shadow-[0_0_8px_rgba(0,191,255,0.8)]" style={{ width: `${done}%` }} />
          </div>
          <span className="w-12 text-right text-lg font-semibold">{done}%</span>
        </div>
      </div>
      <Svg d={ICON.chevron} size={20} className="text-ink-dim" />
    </Link>
  );
}

/** A glowing section card with an icon, a title and a subtitle (design 07's heading style). */
export function Panel({ icon, title, sub, aside, className = "", children }: {
  icon: string; title: ReactNode; sub?: ReactNode; aside?: ReactNode; className?: string; children: ReactNode;
}) {
  return (
    <section className={`glass flex min-w-0 flex-col p-3 transition-shadow duration-200 hover:shadow-[0_0_30px_rgba(0,191,255,0.22),0_10px_30px_rgba(0,0,0,0.35)] ${className}`}>
      <header className="mb-1.5 flex items-center gap-2.5">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl border border-cyan/50 bg-cyan/10 text-cyan shadow-[0_0_14px_rgba(0,191,255,0.4)]">
          <Svg d={icon} size={21} />
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="truncate font-display text-[15px] font-semibold leading-tight" title={typeof title === "string" ? title : undefined}>{title}</h2>
          {sub && <p className="truncate text-[11px] text-ink-dim" title={typeof sub === "string" ? sub : undefined}>{sub}</p>}
        </div>
        {aside}
      </header>
      {children}
    </section>
  );
}

/**
 * The design kit, for every page (written against the design boards):
 *  - Card: the board's glass panel with a bold title row. `tone` lights it ok / violet / warn.
 *  - Kpi: a centred stat tile (big number, label under it). Pass `to` to make it a link.
 *  - Badge: a small pill; StatusChip: the glowing "Healthy"-style chip with a dot; CountBadge: the red count.
 *  - Progress: the cyan glowing bar; Avatar / Person (components/Person.tsx): portrait or gradient-ring initials.
 *  - Brand (components/Brand.tsx): a workspace's real logo, or an initial tile.
 *  - CSS: .glass .glass-ok .glass-violet .glass-warn (cards), .nav-active, .btn-glow, .label; colour tokens
 *    in src/theme/tokens.ts (navy-950 #071321 ... cyan #00BFFF, violet #895CFF, ok, warn, bad, ink).
 *  - The shell (app/Shell.tsx) owns the sidebar, top bar (title + subtitle from app/sections.ts) and command bar.
 */
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

const CARD_TONE: Record<string, string> = { ok: "glass-ok", violet: "glass-violet", warn: "glass-warn" };

/** A card heading's icon tile: a glowing coloured square, as on the Command Center. */
export function IconTile({ d, tone = "#00BFFF", size = 36 }: { d: string; tone?: string; size?: number }) {
  return (
    <span
      className="grid shrink-0 place-items-center rounded-xl border"
      style={{ width: size, height: size, color: tone, borderColor: `${tone}80`, background: `${tone}1a`, boxShadow: `0 0 14px ${tone}66` }}
    >
      <svg width={size * 0.58} height={size * 0.58} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        <path d={d} />
      </svg>
    </span>
  );
}

/** `icon` (an SVG path) adds the coloured icon tile and `sub` a line under the title; `accent` tints the glass and its glow. */
export function Card({ title, aside, children, className = "", tone, icon, sub, accent }: {
  title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string; tone?: "ok" | "violet" | "warn";
  icon?: string; sub?: ReactNode; accent?: string;
}) {
  const tint = accent
    ? { borderColor: `${accent}8c`, background: `linear-gradient(160deg, ${accent}30, #0b1a2e 62%)`, boxShadow: `0 0 24px ${accent}40, inset 0 0 28px ${accent}14` }
    : undefined;
  return (
    <section className={`glass p-5 ${tone ? CARD_TONE[tone] : ""} ${className}`} style={tint}>
      {(title || aside) && (
        <header className="mb-3 flex items-center justify-between gap-2.5">
          {icon && <IconTile d={icon} tone={accent} />}
          <div className="min-w-0 flex-1">
            <h2 className="font-display text-[17px] font-bold tracking-tight text-ink">{title}</h2>
            {sub && <p className="truncate text-[11.5px] text-ink-dim">{sub}</p>}
          </div>
          {aside}
        </header>
      )}
      {children}
    </section>
  );
}

/** An empty state: one line of what is missing and, when there is one, a single clear action (a link or a button). */
export function Empty({ children, action }: { children: ReactNode; action?: { label: string; to?: string; onClick?: () => void } }) {
  const cls = "mt-1.5 inline-flex rounded-full border border-cyan/50 bg-cyan/10 px-3 py-1 text-xs font-semibold text-cyan hover:bg-cyan/20";
  return (
    <div className="py-3 text-sm text-ink-dim">
      <p>{children}</p>
      {action &&
        (action.to ? (
          <Link to={action.to} className={cls}>
            {action.label}
          </Link>
        ) : (
          <button type="button" onClick={action.onClick} className={cls}>
            {action.label}
          </button>
        ))}
    </div>
  );
}

export function CountBadge({ n }: { n: number }) {
  if (!n) return null;
  return (
    <span className="grid h-[22px] min-w-[22px] place-items-center rounded-full bg-bad px-1.5 text-[11px] font-bold text-white shadow-[0_0_10px_rgba(255,77,94,0.7)]">
      {n > 99 ? "99+" : n}
    </span>
  );
}

const CHIP_TONE: Record<string, string> = {
  ok: "border-ok/60 bg-ok/15 text-ok shadow-[0_0_10px_rgba(32,217,138,0.35)]",
  warn: "border-warn/60 bg-warn/15 text-warn shadow-[0_0_10px_rgba(255,181,71,0.3)]",
  bad: "border-bad/60 bg-bad/15 text-bad shadow-[0_0_10px_rgba(255,77,94,0.3)]",
  cyan: "border-cyan/60 bg-cyan/15 text-cyan shadow-[0_0_10px_rgba(0,191,255,0.3)]",
};

/** The boards' status chip: a bordered, glowing pill with a dot ("Healthy"). */
export function StatusChip({ tone = "ok", children }: { tone?: "ok" | "warn" | "bad" | "cyan"; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${CHIP_TONE[tone]}`}>
      <span className={`h-1.5 w-1.5 rounded-full bg-current ${tone === "ok" || tone === "cyan" ? "fx-live" : ""}`} />
      {children}
    </span>
  );
}

const TONES: Record<string, string> = {
  ok: "bg-ok/15 text-ok", warn: "bg-warn/15 text-warn", bad: "bg-bad/15 text-bad",
  cyan: "bg-cyan/15 text-cyan", violet: "bg-violet/15 text-violet", dim: "bg-white/5 text-ink-dim",
};

export function Badge({ tone = "dim", children }: { tone?: keyof typeof TONES | string; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold ${TONES[tone] ?? TONES.dim}`}>
      {children}
    </span>
  );
}

export function Progress({ value, tone = "#00BFFF" }: { value: number; tone?: string }) {
  const width = Math.max(0, Math.min(100, value));
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-white/10" role="progressbar"
      aria-valuenow={Math.round(width)} aria-valuemin={0} aria-valuemax={100}>
      <div className="h-full rounded-full" style={{ width: `${width}%`, background: tone, boxShadow: `0 0 10px ${tone}` }} />
    </div>
  );
}

export function Kpi({ label, value, hint, tone = "#00BFFF", to, className = "" }: {
  label: string; value: ReactNode; hint?: string; tone?: string; to?: string; className?: string;
}) {
  const body = (
    <>
      <p className="font-display text-[28px] font-extrabold leading-none" style={{ color: tone, textShadow: `0 0 14px ${tone}88` }}>{value}</p>
      <p className="mt-2 text-[13px] font-medium text-ink">{label}</p>
      {hint && <p className="mt-0.5 text-[11px] text-ink-dim">{hint}</p>}
    </>
  );
  const box = `glass flex flex-col items-center justify-center px-3 py-4 text-center ${className}`;
  // The Command Center's tile: the glass tinted with the tile's colour and lit with its glow.
  const style = { borderColor: tone, background: `linear-gradient(165deg, ${tone}4d, ${tone}14 65%, transparent), #0a1a2e`, boxShadow: `0 0 22px ${tone}66, inset 0 0 26px ${tone}26` };
  return to ? (
    <Link to={to} style={style} className={`${box} hover:brightness-125`}>{body}</Link>
  ) : (
    <div style={style} className={box}>{body}</div>
  );
}

export function Avatar({ initials, colour }: { initials: string; colour: string }) {
  return (
    <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full font-display text-sm font-bold text-navy-950"
      style={{ background: colour || "#00BFFF" }}>
      {initials}
    </span>
  );
}

export const STATE_TONE: Record<string, string> = {
  idle: "dim", thinking: "violet", working: "cyan", "waiting on you": "warn", blocked: "bad",
  reviewing: "violet", paused: "dim", error: "bad",
};

export function clock(iso: string, zone?: string): string {
  const moment = new Date(iso);
  if (Number.isNaN(moment.getTime())) return "";
  return moment.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: zone });
}

/** What an event says, in words, without exposing raw payloads. */
export function describe(type: string, data: Record<string, unknown>): string {
  const text = (k: string) => (typeof data[k] === "string" ? (data[k] as string) : "");
  const title = text("title") || text("detail") || text("doing") || text("result");
  const label = type.replace(/^\w+\./, "").replace(/_/g, " ");
  return title ? `${label}: ${title}` : label;
}

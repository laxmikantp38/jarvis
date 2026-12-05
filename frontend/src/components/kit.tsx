import type { ReactNode } from "react";

/** Day and time in the owner's zone, e.g. "28 Nov, 13:05". */
export function stamp(iso: string, zone?: string): string {
  const moment = new Date(iso);
  if (!iso || Number.isNaN(moment.getTime())) return "";
  return moment.toLocaleString("en-IN", {
    day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false, timeZone: zone,
  });
}

export function ago(iso: string, now = Date.now()): string {
  const moment = new Date(iso).getTime();
  if (!iso || Number.isNaN(moment)) return "never";
  const seconds = Math.max(0, Math.round((now - moment) / 1000));
  if (seconds >= 86400) return `${Math.floor(seconds / 86400)}d ago`;
  if (seconds >= 3600) return `${Math.floor(seconds / 3600)}h ago`;
  if (seconds >= 60) return `${Math.floor(seconds / 60)}m ago`;
  return `${seconds}s ago`;
}

export function money(value: number): string {
  return value < 1 ? `$${value.toFixed(4)}` : `$${value.toFixed(2)}`;
}

export function Table({ heads, children }: { heads: string[]; children: ReactNode }) {
  return (
    <div className="scroll overflow-x-auto">
      <table className="w-full min-w-[34rem] text-left text-sm">
        <thead>
          <tr className="label">
            {heads.map((h, i) => (
              <th key={`${h}${i}`} className="px-2 py-2 font-semibold">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-white/5">{children}</tbody>
      </table>
    </div>
  );
}

export const FIELD =
  "rounded-lg border border-white/10 bg-navy-800/70 px-2.5 py-1.5 text-sm text-ink placeholder:text-ink-dim/70 focus:border-cyan/60 focus:outline-none";
export const BUTTON =
  "rounded-lg border border-white/15 bg-white/5 px-3 py-1.5 text-sm font-semibold hover:bg-white/10 disabled:cursor-not-allowed disabled:opacity-40";
export const BUTTON_PRIMARY =
  "rounded-lg bg-cyan px-3 py-1.5 text-sm font-semibold text-navy-950 hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40";

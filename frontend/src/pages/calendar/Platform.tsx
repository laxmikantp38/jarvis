import type { CalendarItem } from "../../lib/workspaceTypes";

type Known = "instagram" | "facebook" | "youtube";

/** The platform a post or reel is planned for: the last part of its detail line ("short video · instagram/youtube"). */
export function platformOf(item: CalendarItem): Known | "" {
  if (item.kind !== "post" && item.kind !== "reel") return "";
  const last = item.detail.split("·").pop()?.toLowerCase() ?? "";
  return (["instagram", "facebook", "youtube"] as const).find((p) => last.includes(p)) ?? "";
}

const BOX = "grid h-10 w-10 shrink-0 place-items-center rounded-xl";

/** A platform's tile as on the board; anything else (deadline, trigger) gets a neutral glyph tile. */
export function PlatformIcon({ item }: { item: CalendarItem }) {
  const p = platformOf(item);
  if (p === "instagram") {
    return (
      <span className={BOX} style={{ background: "linear-gradient(135deg,#f9a03f,#e1306c 50%,#833ab4)" }} aria-hidden>
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2"><rect x="4" y="4" width="16" height="16" rx="5" /><circle cx="12" cy="12" r="3.6" /><circle cx="17" cy="7" r="0.8" fill="#fff" /></svg>
      </span>
    );
  }
  if (p === "facebook") {
    return (
      <span className={BOX} style={{ background: "#1877f2" }} aria-hidden>
        <svg width="20" height="20" viewBox="0 0 24 24" fill="#fff"><path d="M13.5 21v-7.5H16l.5-3h-3V8.6c0-.9.3-1.5 1.6-1.5h1.5V4.4C16.3 4.3 15.4 4.2 14.5 4.2c-2.3 0-3.9 1.4-3.9 4v2.3H8v3h2.6V21z" /></svg>
      </span>
    );
  }
  if (p === "youtube") {
    return (
      <span className={BOX} style={{ background: "#ff0033" }} aria-hidden>
        <svg width="20" height="20" viewBox="0 0 24 24" fill="#fff"><path d="M9.5 8v8l7-4z" /></svg>
      </span>
    );
  }
  return (
    <span className={`${BOX} bg-white/10 text-cyan`} aria-hidden>
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><rect x="4" y="5" width="16" height="15" rx="2" /><path d="M4 10h16M9 3v4M15 3v4" /></svg>
    </span>
  );
}

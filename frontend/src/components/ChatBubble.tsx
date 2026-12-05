import { useState } from "react";
import type { ReactNode } from "react";
import type { TalkLine } from "../lib/types";
import { Markdown, preview } from "./Markdown";
import type { Pickable } from "./MemberPicker";
import { Person } from "./Person";

/**
 * One message. The owner's are on the right in cyan; a member's are on the left in glass, with the avatar and name.
 * A job's result arrives with a short human `brief`; the full text (and the job id) sits behind "Details".
 */
export function Bubble({
  line,
  who,
  children,
  fresh = false,
  footer,
}: {
  line: TalkLine;
  who?: Pickable;
  children?: ReactNode;
  fresh?: boolean;
  /** Under the bubble, beside nothing else: the good / poor icons on an employee's reply. */
  footer?: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [details, setDetails] = useState(false);
  const mine = line.speaker === "you";
  const brief = line.brief?.trim() ?? "";
  const { short, long } = preview(line.text);
  const shown = brief ? brief : open || !long ? line.text : short;
  return (
    <div className={`chat-row group flex flex-col ${mine ? "items-end" : "items-start"} ${fresh ? "chat-in" : ""}`}>
      <div className={`max-w-[85%] rounded-2xl px-3.5 py-2 text-sm leading-relaxed ${mine ? "bubble-you rounded-br-md" : "bubble-them rounded-bl-md"}`}>
        {who && !mine && (
          <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-cyan">
            <Person name={who.name} initials={who.initials} colour={who.colour} photo={who.photo} size="sm" />
            {who.name}
          </div>
        )}
        <Markdown text={shown} />
        {brief && (
          <button type="button" aria-expanded={details} className="mt-1 text-xs text-cyan underline" onClick={() => setDetails(!details)}>
            Details
          </button>
        )}
        {brief && details && (
          <div className="mt-1.5 rounded-lg border border-white/10 bg-black/30 p-2 text-xs text-ink/90" aria-label="Full result">
            <Markdown text={line.text} />
            {line.job && <p className="mt-1.5 text-ink-dim">Job {line.job}</p>}
          </div>
        )}
        {!brief && long && (
          <button type="button" className="mt-1 text-xs text-cyan underline" onClick={() => setOpen(!open)}>
            {open ? "Show less" : "Show more"}
          </button>
        )}
        {children}
      </div>
      {line.at && <span className="chat-time mt-0.5 px-1 text-[10px] text-ink-dim">{line.at}</span>}
      {footer}
    </div>
  );
}

/** "Today" for the current day, else the stored day ("29 Nov"), as a thin divider between days. */
export function DayDivider({ day }: { day: string }) {
  const today = new Date().toLocaleDateString("en-GB", { day: "2-digit", month: "short" });
  return (
    <div role="separator" className="flex items-center gap-3 py-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-ink-dim">
      <span className="h-px flex-1 bg-gradient-to-r from-transparent to-cyan/30" />
      {day === today ? "Today" : day}
      <span className="h-px flex-1 bg-gradient-to-l from-transparent to-cyan/30" />
    </div>
  );
}

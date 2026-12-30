import type { ReactNode } from "react";
import type { Pickable } from "./MemberPicker";
import { Person } from "./Person";

const DOT: Record<string, string> = {
  working: "bg-cyan",
  thinking: "bg-cyan",
  idle: "bg-ok",
  "waiting on you": "bg-warn",
  blocked: "bg-bad",
  reviewing: "bg-violet",
  paused: "bg-white/40",
  error: "bg-bad",
};

/** The minimised chat icon: a glowing orb, with how many replies came in while it was closed. */
export function ChatOrb({ count, onOpen }: { count: number; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={onOpen}
      aria-label={count > 0 ? "Open conversation (new reply)" : "Open conversation"}
      title="Conversation"
      className="chat-orb fixed bottom-[calc(var(--foot,0px)/var(--zoom,1)+1.5rem)] right-6 z-30 grid h-14 w-14 place-items-center rounded-full text-cyan hover:brightness-125"
    >
      <svg aria-hidden viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M21 12a8 8 0 01-11.6 7.1L4 20l1-4.6A8 8 0 1121 12z" />
      </svg>
      {count > 0 && (
        <span
          role="status"
          aria-label={`${count} new ${count === 1 ? "reply" : "replies"}`}
          className="absolute -right-1 -top-1 grid h-[22px] min-w-[22px] place-items-center rounded-full bg-bad px-1.5 text-[11px] font-bold leading-none text-white shadow-[0_0_10px_rgba(255,77,94,0.8)]"
        >
          {count > 99 ? "99+" : count}
        </span>
      )}
    </button>
  );
}

/** The panel's header: who the owner is talking to (avatar, live status dot, title) and the window controls. */
export function PanelHeader({
  who,
  title,
  state,
  size,
  onSize,
  extra,
}: {
  who?: Pickable;
  title: string;
  state: string;
  size: "normal" | "min" | "max";
  onSize: (next: "normal" | "min" | "max") => void;
  /** Controls beside the window buttons, such as the model picker. */
  extra?: ReactNode;
}) {
  const btn = "grid h-7 w-7 place-items-center rounded-lg text-ink-dim hover:bg-white/10 hover:text-ink";
  return (
    <header className="flex items-center justify-between gap-2 border-b border-white/10 px-4 py-2.5">
      <div className="flex min-w-0 items-center gap-2.5">
        {who && (
          <span className="relative shrink-0">
            <Person name={who.name} initials={who.initials} colour={who.colour} photo={who.photo} size="sm" />
            <span
              role="img"
              aria-label={state || "online"}
              className={`absolute -bottom-0.5 -right-0.5 h-2.5 w-2.5 rounded-full border-2 border-[#0b1a2e] ${DOT[state] ?? "bg-ok"} ${state === "working" || state === "thinking" ? "fx-live" : ""}`}
            />
          </span>
        )}
        <div className="min-w-0 leading-tight">
          <p className="truncate font-display text-sm font-semibold">{who?.name ?? "Conversation"}</p>
          <p className="label truncate !text-[10px]">{title || "Conversation"}</p>
        </div>
      </div>
      <span className="flex min-w-0 items-center gap-1">
        {extra}
        <button type="button" className={btn} onClick={() => onSize("min")} aria-label="Minimise conversation">
          —
        </button>
        <button type="button" className={btn} onClick={() => onSize(size === "max" ? "normal" : "max")} aria-label={size === "max" ? "Restore conversation" : "Maximise conversation"}>
          {size === "max" ? "❐" : "□"}
        </button>
        <button type="button" className={btn} onClick={() => onSize("min")} aria-label="Close conversation">
          ✕
        </button>
      </span>
    </header>
  );
}

/** "<name> is typing" with three dots; the dots move only while animations are on. */
export function Typing({ name }: { name: string }) {
  return (
    <p role="status" className="flex items-center text-xs italic text-ink-dim">
      <span>{name} is typing</span>
      <span aria-hidden className="typing-dots ml-0.5">
        <span />
        <span />
        <span />
      </span>
    </p>
  );
}

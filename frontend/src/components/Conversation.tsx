import { Fragment, useCallback, useEffect, useState } from "react";
import { decideApproval, fetchConversation, getJson, newConversation } from "../lib/api";
import { useLive } from "../lib/live";
import type { TalkLine } from "../lib/types";
import { Bubble, DayDivider } from "./ChatBubble";
import { RateReply } from "./RateReply";
import type { Pickable } from "./MemberPicker";

/**
 * The top of the conversation panel: older stored messages on request, and "New conversation".
 * `shown` is how many lines the panel already shows, so this re-checks when that changes.
 */
export function ConversationTools({
  shown,
  onReset,
  member = "chief",
}: {
  shown: number;
  onReset: () => void;
  member?: string;
}) {
  const [earlier, setEarlier] = useState<TalkLine[]>([]);
  const [more, setMore] = useState(false);
  const [cursor, setCursor] = useState(0);
  const [window, setWindow] = useState(0);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);

  // Whether older messages exist, read again whenever the panel's own lines change. When the
  // panel's window has moved on, what was loaded above it would leave a gap, so it starts over.
  useEffect(() => {
    let live = true;
    fetchConversation(member)
      .then((page) => {
        if (!live) return;
        if (page.cursor !== window) {
          setEarlier([]);
          setWindow(page.cursor);
          setMore(page.more);
          setCursor(page.cursor);
        }
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shown, member]);

  const loadEarlier = useCallback(async () => {
    if (loading) return;
    setLoading(true);
    setFailed(false);
    try {
      const page = await fetchConversation(member, cursor);
      setEarlier((found) => {
        const have = new Set(found.map((l) => l.id));
        return [...page.lines.filter((l) => !have.has(l.id)), ...found];
      });
      setMore(page.more);
      setCursor(page.cursor);
    } catch {
      setFailed(true);
    } finally {
      setLoading(false);
    }
  }, [cursor, loading, member]);

  const startNew = useCallback(async () => {
    try {
      await newConversation(member);
      setEarlier([]);
      setWindow(0);
      onReset();
    } catch {
      setFailed(true);
    }
  }, [member, onReset]);

  return (
    <>
      <div className="flex items-center justify-between text-xs text-ink-dim">
        {more ? (
          <button type="button" className="underline hover:text-ink disabled:opacity-50" disabled={loading} onClick={() => void loadEarlier()}>
            Load earlier
          </button>
        ) : (
          <span />
        )}
        {/* The team chat is every thread at once: a new conversation is started per member. */}
        {member !== "team" && (
          <button type="button" className="underline hover:text-ink" onClick={() => void startNew()}>
            New conversation
          </button>
        )}
      </div>
      {failed && <p className="text-xs text-bad">That did not work; try again.</p>}
      {earlier.map((line, i) => (
        <p
          key={`e${line.id ?? i}`}
          className={`max-w-[85%] whitespace-pre-wrap rounded-2xl px-3.5 py-2 text-sm opacity-70 ${line.speaker === "you" ? "bubble-you ml-auto rounded-br-md" : "bubble-them rounded-bl-md"}`}
        >
          {line.text}
        </p>
      ))}
    </>
  );
}

export { Markdown, preview } from "./Markdown";

interface Pending {
  id: string;
  expires_at: string;
}
interface Decided {
  id: string;
  outcome: string;
}
interface Approvals {
  pending: Pending[];
  history: Decided[];
}

const OUTCOME_WORD: Record<string, string> = {
  granted: "Approved",
  used: "Approved",
  refused: "Declined",
  expired: "Expired",
};

/** What each approval id is now, read from the server and again whenever an approval event arrives. */
function useApprovalStates(wanted: boolean) {
  const { lastEvent } = useLive();
  const [state, setState] = useState<Approvals | null>(null);
  const [version, setVersion] = useState(0);
  const approvalEvent = lastEvent?.type.startsWith("approval.") ? lastEvent.id : 0;
  useEffect(() => {
    if (!wanted) return;
    let live = true;
    getJson<Approvals>("/api/approvals")
      .then((found) => live && setState(found))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [wanted, approvalEvent, version]);
  return { state, again: () => setVersion((v) => v + 1) };
}

export function statusOf(id: string, state: Approvals | null, now: number): string {
  if (state === null) return "";
  const open = state.pending.find((p) => p.id === id);
  if (open) return new Date(open.expires_at).getTime() <= now ? "Expired" : "";
  const done = state.history.find((h) => h.id === id);
  return done ? (OUTCOME_WORD[done.outcome] ?? "Done") : "Done";
}

function ApprovalCard({ line, state, again, who }: { line: TalkLine; state: Approvals | null; again: () => void; who?: Pickable }) {
  const payload = (line.payload ?? {}) as Record<string, unknown>;
  const id = String(payload.approval_id ?? "");
  const [details, setDetails] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const settled = statusOf(id, state, Date.now());
  const level = Number(payload.level ?? 2);

  const decide = async (verb: "approve" | "deny") => {
    if (verb === "approve" && level >= 3 && !window.confirm("This cannot be undone. Approve it?")) return;
    setBusy(true);
    try {
      const result = await decideApproval(id, verb);
      if (!result.ok) setNote(result.message);
    } catch {
      setNote("That did not go through.");
    } finally {
      setBusy(false);
      again();
    }
  };

  return (
    <div className="bubble-them max-w-[85%] rounded-2xl border !border-cyan/40 px-3.5 py-2 text-sm" aria-label="Approval">
      {who && <div className="mb-1 text-xs font-semibold text-cyan">{who.name}</div>}
      <div className="whitespace-pre-line font-medium">{String(payload.summary ?? line.text)}</div>
      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
        <span className="rounded-full bg-cyan/15 px-2 py-0.5 text-cyan">{String(payload.risk ?? "Needs your OK")}</span>
        <button type="button" className="text-ink-dim underline" onClick={() => setDetails(!details)}>
          Details
        </button>
      </div>
      {details && (
        <pre className="mt-1 whitespace-pre-wrap break-words rounded bg-black/30 p-2 text-xs text-ink-dim">
          {String(payload.details ?? "")}
          {payload.expires_at ? `\nExpires ${new Date(String(payload.expires_at)).toLocaleTimeString()}` : ""}
        </pre>
      )}
      {settled ? (
        <div className="mt-2 text-xs text-ink-dim" role="status">
          {settled}
        </div>
      ) : (
        <div className="mt-2 flex gap-2">
          <button type="button" disabled={busy} className="rounded-lg bg-cyan/25 px-3 py-1 text-xs hover:bg-cyan/40 disabled:opacity-50" onClick={() => void decide("approve")}>
            Approve
          </button>
          <button type="button" disabled={busy} className="rounded-lg bg-white/10 px-3 py-1 text-xs hover:bg-white/20 disabled:opacity-50" onClick={() => void decide("deny")}>
            Decline
          </button>
        </div>
      )}
      {note && <p className="mt-1 text-xs text-bad">{note}</p>}
    </div>
  );
}

function Chips({ items, onSend }: { items: string[]; onSend: (text: string) => void }) {
  return (
    <div className="mt-2 flex flex-wrap gap-2">
      {items.map((item) => (
        <button key={item} type="button" className="lift rounded-full border border-cyan/40 bg-cyan/5 px-3 py-1 text-xs text-cyan hover:bg-cyan/15" onClick={() => onSend(item)}>
          {item}
        </button>
      ))}
    </div>
  );
}

/** The panel's lines: plain messages (markdown, "Details"), day dividers, approval cards and suggestion chips. */
export function ChatLines({
  lines,
  onSend,
  speaker,
  speakers,
}: {
  lines: TalkLine[];
  onSend: (text: string) => void;
  speaker?: Pickable;
  /** In the team chat: each line is labelled with whoever said it. */
  speakers?: Pickable[];
}) {
  const { state, again } = useApprovalStates(lines.some((l) => l.kind === "approval"));
  // Lines that were already there when the panel opened do not slide in again; only later arrivals do.
  const [first] = useState(() => lines.length);
  return (
    <>
      {lines.map((line, i) => {
        const key = `${line.id ?? line.at}-${i}`;
        const divider = line.day && line.day !== lines[i - 1]?.day ? <DayDivider key={`d${key}`} day={line.day} /> : null;
        if (line.kind === "approval")
          return (
            <Fragment key={key}>
              {divider}
              <ApprovalCard line={line} state={state} again={again} who={speakers?.find((p) => p.key === line.speaker)} />
            </Fragment>
          );
        const items = line.kind === "suggestions" ? ((line.payload?.items as string[] | undefined) ?? []) : [];
        const rateable = line.speaker !== "you" && Boolean(line.job) && line.kind !== "suggestions";
        return (
          <Fragment key={key}>
            {divider}
            <Bubble line={line} who={speakers ? speakers.find((p) => p.key === line.speaker) : speaker} fresh={i >= first} footer={rateable ? <RateReply line={line} /> : undefined}>
              {items.length > 0 && <Chips items={items} onSend={onSend} />}
            </Bubble>
          </Fragment>
        );
      })}
    </>
  );
}

import { useEffect, useMemo, useState } from "react";
import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { ICON as GLYPH } from "./command/parts";
import { ago, stamp } from "../components/kit";
import { Card, Empty, describe } from "../components/ui";
import { decideApproval } from "../lib/api";
import { useLive } from "../lib/live";
import { useZone } from "../lib/zone";
import {
  CATEGORY_TONE, CHIPS, byChip, countsOf, inWorkspace, isRead, loadRead, markAll, markOne, pruneRead, saveRead, unreadOf,
} from "../lib/notify";
import type { ReadState } from "../lib/notify";
import { useResource } from "../lib/resource";
import type { Approvals as ApprovalsData, PendingApproval } from "../lib/types";
import type { Feed, FeedItem } from "../lib/workTypes";

const ICON: Record<string, string> = {
  tasks: "M5 12l4 4 10-10",
  approvals: "M12 3l9 16H3zM12 10v4M12 17v.5",
  development: "M8 8l-5 4 5 4M16 8l5 4-5 4",
  marketing: "M4 13v-2l12-5v12L4 13zM7 14l1 5h3l-1-4",
  videos: "M4 6h11v12H4zM15 10l5-3v10l-5-3z",
  alarms: "M12 7v5l3 2M12 21a8 8 0 100-16 8 8 0 000 16z",
  system: "M12 15a3 3 0 100-6 3 3 0 000 6zM12 3v3M12 18v3M3 12h3M18 12h3",
};

function Row({ item, zone, read, onRead, pending, onDecide, busy }: {
  item: FeedItem; zone: string; read: boolean; onRead: () => void;
  pending?: PendingApproval; onDecide: (a: PendingApproval, verb: "approve" | "deny") => void; busy: boolean;
}) {
  const lead = item.categories[0] ?? "system";
  const colour = CATEGORY_TONE[lead] ?? "#94A8BA";
  const detail = [item.member_name, item.workspace].filter(Boolean).join(" · ");
  return (
    <li className={`glass flex items-start gap-3 px-3 py-3 ${read ? "opacity-70" : ""}`} style={{ borderColor: `${colour}77`, background: `linear-gradient(100deg, ${colour}2e, #0b1a2e 55%)`, boxShadow: `0 0 18px ${colour}33, inset 0 0 22px ${colour}12` }}>
      <button
        type="button"
        onClick={onRead}
        aria-label={`${read ? "" : "Unread: "}${describe(item.type, item.data)}`}
        className="flex min-w-0 flex-1 items-start gap-3 text-left"
      >
        <span
          aria-hidden
          className="grid h-11 w-11 shrink-0 place-items-center rounded-xl"
          style={{ background: `${colour}33`, color: colour, boxShadow: `0 0 14px ${colour}55, inset 0 0 0 1px ${colour}88` }}
        >
          <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d={ICON[lead] ?? ICON.system} />
          </svg>
        </span>
        <span className="min-w-0 flex-1">
          <span className={`block text-[15px] ${read ? "font-medium text-ink-dim" : "font-bold"}`}>{describe(item.type, item.data)}</span>
          {detail && <span className="mt-0.5 block text-xs text-ink-dim">{detail}</span>}
          {pending && <span className="mt-0.5 block text-xs text-ink-dim">{pending.action}{pending.target ? ` on ${pending.target}` : ""}</span>}
        </span>
      </button>
      <span className="flex shrink-0 flex-col items-end gap-2">
        <span className="whitespace-nowrap text-xs text-ink-dim" title={stamp(item.at, zone)}>{item.at ? ago(item.at) : ""}</span>
        {pending && (
          <span className="flex gap-1.5">
            <button disabled={busy} onClick={() => onDecide(pending, "approve")} className="rounded-lg border border-ok/60 bg-ok/15 px-3 py-1 text-xs font-bold text-ok hover:bg-ok/25 disabled:opacity-40">Approve</button>
            <button disabled={busy} onClick={() => onDecide(pending, "deny")} className="rounded-lg border border-bad/60 bg-bad/15 px-3 py-1 text-xs font-bold text-bad hover:bg-bad/25 disabled:opacity-40">Reject</button>
          </span>
        )}
      </span>
    </li>
  );
}

function Policy({ feed }: { feed: Feed }) {
  const p = feed.policy;
  const t = feed.today;
  return (
    <div className="contents">
      <Card icon={GLYPH.bell} accent="#00BFFF" title="Notification policy">
        <dl className="space-y-2 text-sm">
          <div className="flex justify-between gap-3"><dt className="text-ink-dim">Quiet hours</dt><dd>{p.quiet_hours || "none"}</dd></div>
          <div className="flex justify-between gap-3"><dt className="text-ink-dim">Blackouts</dt><dd>{p.blackouts.join(", ") || "none"}</dd></div>
          <div className="flex justify-between gap-3"><dt className="text-ink-dim">Daily budget</dt><dd>{p.daily_budget} a day</dd></div>
        </dl>
        <p className="mt-3 text-[11px] text-ink-dim">Set in config.toml under [notifications]. Critical and important alerts are never held back.</p>
      </Card>
      <Card icon={GLYPH.bars} accent="#20D98A" title="Today">
        <dl className="space-y-2 text-sm">
          {([["delivered", "Delivered", t.delivered], ["held", "Held for a quiet window", t.held], ["batched", "Folded into a briefing", t.batched], ["duplicates", "Duplicates suppressed", t.duplicates], ["failed", "Failed", t.failed], ["still_held", "Still held", t.still_held]] as const).map(([id, l, v]) => (
            <div key={id} className="flex justify-between gap-3"><dt className="text-ink-dim">{l}</dt><dd>{v}</dd></div>
          ))}
        </dl>
      </Card>
    </div>
  );
}

export function Notifications() {
  const { overview, project, refresh } = useLive();
  const cue = overview?.last_event_id ?? 0;
  const { data, error, loading } = useResource<Feed>("/api/notifications?limit=200", cue, 60_000);
  const approvals = useResource<ApprovalsData>("/api/approvals", cue, 60_000);
  const waiting = new Map((approvals.data?.pending ?? []).map((a) => [a.id, a]));
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const decide = async (a: PendingApproval, verb: "approve" | "deny") => {
    if (verb === "approve" && a.level >= 3 &&
      !window.confirm(`High risk (L${a.level}): ${a.action} on ${a.target || "the target"}.
Approve it?`)) return;
    setBusy(a.id);
    const result = await decideApproval(a.id, verb);
    setBusy("");
    setNote({ ok: result.ok, text: result.message });
    approvals.reload();
    refresh?.();
  };
  const [chip, setChip] = useState("all");
  const [read, setRead] = useState<ReadState>(loadRead);
  const oldest = data?.items.length ? Math.min(...data.items.map((i) => i.id)) : 0;
  useEffect(() => saveRead(oldest ? pruneRead(read, oldest) : read), [read, oldest]);

  const scoped = useMemo(() => (data?.items ?? []).filter((i) => inWorkspace(i, project)), [data, project]);
  const shown = byChip(scoped, chip);
  const counts = countsOf(scoped);
  const unread = unreadOf(read, scoped);
  const zone = useZone();

  return (
    <>
    <OfficeBackdrop />
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div role="group" aria-label="Filter" className="flex flex-wrap gap-2">
          {CHIPS.map(([id, label]) => (
            <button
              key={id}
              aria-pressed={chip === id}
              onClick={() => setChip(id)}
              className={`rounded-full border px-4 py-1.5 text-sm font-semibold ${chip === id ? "btn-glow border-cyan" : "border-cyan/30 bg-navy-900/60 text-ink-dim hover:border-cyan/60 hover:text-ink"}`}
            >
              {label} <span className="opacity-70">({counts[id]})</span>
            </button>
          ))}
        </div>
        <div className="flex items-center gap-3">
          <span className="text-sm text-ink-dim">{unread ? `${unread} unread` : "All caught up"}</span>
          <button
            className="rounded-xl border border-cyan/40 bg-cyan/10 px-4 py-1.5 text-sm font-semibold text-cyan hover:bg-cyan/20 disabled:opacity-40"
            disabled={!unread}
            onClick={() => setRead((s) => markAll(s, scoped))}
          >
            Mark all read
          </button>
        </div>
      </div>
      {note && <p role="status" className={`glass px-4 py-2 text-sm ${note.ok ? "text-ok" : "text-warn"}`}>{note.text}</p>}
      {!data ? (
        <Card title="Notifications"><Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty></Card>
      ) : (
        <div className="space-y-4">
          <section aria-label="Feed">
            {error && <p role="alert" className="mb-2 text-sm text-warn">Could not refresh: {error}</p>}
            {shown.length === 0 ? (
              <Card title="Feed"><Empty>{chip === "all" ? "Nothing has happened yet. Events appear here as they happen." : "Nothing in this group."}</Empty></Card>
            ) : (
              <ul className="space-y-3">
                {shown.map((i) => (
                  <Row
                    key={i.id} item={i} zone={zone} read={isRead(read, i.id)} onRead={() => setRead((s) => markOne(s, i.id))}
                    pending={i.type === "approval.requested" ? waiting.get(String(i.data.approval_id ?? "")) : undefined}
                    onDecide={decide} busy={busy === String(i.data.approval_id ?? "")}
                  />
                ))}
              </ul>
            )}
          </section>
          <details className="glass px-5 py-3">
            <summary className="cursor-pointer font-display text-[15px] font-bold">Notification policy and today</summary>
            <div className="mt-3 grid gap-4 lg:grid-cols-2"><Policy feed={data} /></div>
          </details>
        </div>
      )}
    </div>
    </>
  );
}

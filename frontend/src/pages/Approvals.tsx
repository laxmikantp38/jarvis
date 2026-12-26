import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { PillTabs } from "../components/PillTabs";
import { BUTTON, Table, stamp } from "../components/kit";
import { Badge, Card, Empty } from "../components/ui";
import { decideApproval } from "../lib/api";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import type {
  ActionRecord, Approvals as ApprovalsData, DecidedApproval, PendingApproval, ToolSpec,
} from "../lib/types";

const POLL_MS = 30_000;
const OUTCOME_TONE: Record<string, string> = { granted: "ok", used: "ok", refused: "bad", expired: "warn" };
const OUTCOME_WORD: Record<string, string> = {
  granted: "approved", used: "approved and done", refused: "refused", expired: "expired",
};
const RESULT_TONE: Record<string, string> = { succeeded: "ok", partial: "warn", failed: "bad", refused: "warn" };

const TABS = [
  ["pending", "Approvals"],
  ["log", "Action log"],
  ["tools", "Tool permissions"],
] as const;
type Tab = (typeof TABS)[number][0];

/** Whole minutes left, negative once the window has closed. */
function minutesLeft(expires: string, now: number): number {
  return Math.floor((new Date(expires).getTime() - now) / 60000);
}

function Pending({ item, now, zone, busy, onDecide }: {
  item: PendingApproval; now: number; zone: string; busy: boolean; onDecide: (item: PendingApproval, verb: "approve" | "deny") => void;
}) {
  const high = item.level >= 3;
  const minutes = minutesLeft(item.expires_at, now);
  const expired = Number.isNaN(minutes) ? false : minutes < 0;
  const timeLeft = expired ? "expired" : minutes < 1 ? "less than a minute left" : `${minutes} min left`;
  return (
    <li className="glass p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="flex flex-wrap items-center gap-2">
            <Badge tone={high ? "bad" : "warn"}>L{item.level}</Badge>
            <span className="font-display text-lg font-bold">{item.action}</span>
          </p>
          <p className="mt-1 text-sm text-ink-dim">
            Target: <span className="text-ink">{item.target || "not stated"}</span>
          </p>
          {item.consequences && <p className="mt-1 whitespace-pre-line text-sm text-warn">Cannot be undone: {item.consequences}</p>}
          {item.tool === "marketing.publish" && (
            <p className="mt-1 text-sm">
              <Link className="text-cyan underline" to="/social?tab=approvals">See the post in the approval centre</Link>
              <span className="text-ink-dim"> (media, both captions, Instagram or Facebook only, schedule)</span>
            </p>
          )}
          <p className="mt-2 text-xs text-ink-dim">
            {item.job
              ? `For ${item.job.member_name}'s job "${item.job.title}"${item.project ? ` · ${item.project}` : ""}`
              : "Not tied to a running job"}
            {" · asked "}{stamp(item.requested_at, zone)}{" · "}
            <span className={expired || high ? "text-bad" : ""}>{timeLeft}</span>
          </p>
        </div>
        <div className="flex shrink-0 gap-2">
          <button className={BUTTON} disabled={busy || expired} onClick={() => onDecide(item, "deny")}>Deny</button>
          <button
            className="rounded-lg bg-ok px-3 py-1.5 text-sm font-semibold text-navy-950 hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40"
            disabled={busy || expired}
            onClick={() => onDecide(item, "approve")}
          >
            Approve
          </button>
        </div>
      </div>
      {high && <p className="mt-2 text-xs text-ink-dim">High risk: it can only be approved here, on this machine.</p>}
    </li>
  );
}

function History({ rows, zone }: { rows: DecidedApproval[]; zone: string }) {
  if (!rows.length) return <Empty>No decisions yet.</Empty>;
  return (
    <ul className="divide-y divide-white/5">
      {rows.map((r) => (
        <li key={r.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-sm">
          <Badge tone={OUTCOME_TONE[r.outcome] ?? "dim"}>{OUTCOME_WORD[r.outcome] ?? r.outcome}</Badge>
          <span className="min-w-0 flex-1 truncate">{r.action}{r.target ? ` · ${r.target}` : ""}</span>
          <span className="text-xs text-ink-dim">L{r.level} · {stamp(r.decided_at || r.requested_at, zone)}</span>
        </li>
      ))}
    </ul>
  );
}

function PendingTab({ zone }: { zone: string }) {
  const { lastEvent, refresh } = useLive();
  // A new approval event is the cue to read the list again, not a payload to merge.
  const cue = lastEvent?.type.startsWith("approval.") ? lastEvent.id : null;
  const { data, error, loading, reload } = useResource<ApprovalsData>("/api/approvals", cue, POLL_MS);
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 15_000);
    return () => window.clearInterval(timer);
  }, []);

  const decide = async (item: PendingApproval, verb: "approve" | "deny") => {
    if (verb === "approve" && item.level >= 3 &&
      !window.confirm(`High risk (L${item.level}): ${item.action} on ${item.target || "the target"}.\n${item.consequences ? `Cannot be undone: ${item.consequences}\n` : ""}Approve it?`)) {
      return;
    }
    setBusy(item.id);
    const result = await decideApproval(item.id, verb);
    setBusy("");
    setNote({ ok: result.ok, text: result.message });
    reload(); // an expired or already-decided request leaves the list either way
    refresh();
  };

  if (!data) {
    return loading ? (
      <Card accent="#00BFFF" title="Waiting on you"><Empty>Loading...</Empty></Card>
    ) : (
      <Card accent="#00BFFF" title="Approvals unavailable"><Empty>{error || "Could not load."} Try again shortly.</Empty></Card>
    );
  }
  return (
    <div className="space-y-4">
      <p className="text-sm text-ink-dim">
        {data.pending.length ? `${data.pending.length} waiting on you` : "Nothing waiting"}
      </p>
      {error && <p role="alert" className="text-sm text-warn">Could not refresh: {error}</p>}
      {note && (
        <p role="status" className={`glass px-4 py-2 text-sm ${note.ok ? "text-ok" : "text-warn"}`}>{note.text}</p>
      )}
      {!data.pending.length ? (
        <Card accent="#00BFFF" title="Waiting on you">
          <Empty>Nothing pending. Requests that need your say-so appear here as they happen.</Empty>
        </Card>
      ) : (
        <ul className="space-y-3" aria-label="Pending approvals">
          {data.pending.map((p) => (
            <Pending key={p.id} item={p} now={now} zone={zone} busy={busy === p.id} onDecide={decide} />
          ))}
        </ul>
      )}
      <Card accent="#00BFFF" title="Past decisions" aside={<span className="text-xs text-ink-dim">last 50</span>}>
        <History rows={data.history} zone={zone} />
      </Card>
    </div>
  );
}

function LogTab({ zone }: { zone: string }) {
  const { data, error, loading } = useResource<{ actions: ActionRecord[] }>("/api/approvals/actions", null, POLL_MS);
  if (!data) {
    return <Card accent="#00BFFF" title="Everything it has done"><Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty></Card>;
  }
  return (
    <Card accent="#00BFFF" title="Everything it has done" aside={<span className="text-xs text-ink-dim">newest 100</span>}>
      {data.actions.length ? (
        <Table heads={["When", "Tool", "Level", "Result", "Detail", "Authorised by"]}>
          {data.actions.map((a) => (
            <tr key={a.id} className="align-top">
              <td className="whitespace-nowrap px-2 py-2">{stamp(a.at, zone)}</td>
              <td className="px-2 py-2">{a.tool}</td>
              <td className="px-2 py-2">L{a.level}</td>
              <td className="px-2 py-2"><Badge tone={RESULT_TONE[a.result] ?? "dim"}>{a.result}</Badge></td>
              <td className="px-2 py-2 text-ink-dim">{a.detail || "-"}</td>
              <td className="px-2 py-2">{a.authorised_by || "not required"}</td>
            </tr>
          ))}
        </Table>
      ) : (
        <Empty>Nothing done yet. Every action is recorded here, including failures.</Empty>
      )}
    </Card>
  );
}

function ToolsTab() {
  const { data, error, loading } = useResource<{ tools: ToolSpec[] }>("/api/approvals/tools");
  if (!data) {
    return <Card accent="#00BFFF" title="Tool permissions"><Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty></Card>;
  }
  const levels = [...new Set(data.tools.map((t) => t.level))].sort((a, b) => b - a);
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      {levels.map((level) => {
        const tools = data.tools.filter((t) => t.level === level);
        return (
          <Card
            key={level}
            title={`L${level} - ${tools[0].level_name}`}
            aside={tools[0].needs_approval ? <Badge tone="warn">needs approval</Badge> : undefined}
          >
            <ul className="divide-y divide-white/5">
              {tools.map((t) => (
                <li key={t.name} className="py-2 text-sm">
                  <p className="font-semibold">{t.name}{!t.enabled && <span className="ml-2 text-xs text-ink-dim">(disabled)</span>}</p>
                  <p className="text-ink-dim">{t.capability}</p>
                  <p className="text-xs text-ink-dim">Changes: {t.side_effects}</p>
                </li>
              ))}
            </ul>
          </Card>
        );
      })}
    </div>
  );
}

function isTab(value: string | null): value is Tab {
  return TABS.some(([id]) => id === value);
}

export function Approvals() {
  const [params, setParams] = useSearchParams();
  const asked = params.get("tab");
  const tab: Tab = isTab(asked) ? asked : "pending";
  const zone = useLive().overview?.zone ?? "Asia/Kolkata";
  return (
    <>
    <OfficeBackdrop />
    <div className="space-y-4">
      <header className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="sr-only">Approvals</h2>
        <Link className="text-sm text-cyan underline" to="/">Command Center</Link>
      </header>
      <PillTabs label="Approvals" tabs={TABS} value={tab} onPick={(id) => setParams(id === "pending" ? {} : { tab: id }, { replace: true })} />
      {tab === "pending" && <PendingTab zone={zone} />}
      {tab === "log" && <LogTab zone={zone} />}
      {tab === "tools" && <ToolsTab />}
    </div>
    </>
  );
}

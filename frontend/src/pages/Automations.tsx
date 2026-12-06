import { useState } from "react";
import { Action } from "../components/Action";
import { BUTTON } from "../components/kit";
import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { Switch } from "../components/Switch";
import { Badge, Card, Empty } from "../components/ui";
import { change } from "../lib/api";
import { NOTIFY_LABEL } from "../lib/automations";
import type { AutomationView, AutomationsDoc } from "../lib/automations";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import { AutomationForm } from "./automations/AutomationForm";
import { HistoryDrawer } from "./automations/HistoryDrawer";

const POLL_MS = 30_000;
const TILE = "M4 4h16v16H4zM8 9l3 3-3 3M13 15h3";
const STATUS: Record<AutomationView["status"], [string, string]> = {
  running: ["cyan", "running"],
  scheduled: ["ok", "scheduled"],
  paused: ["warn", "paused"],
  done: ["dim", "done"],
};

function Toggle({ a, done }: { a: AutomationView; done: (message: string) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const flip = async () => {
    if (busy) return;
    setBusy(true);
    setError("");
    const result = await change("POST", `/api/automations/${encodeURIComponent(a.id)}/enabled`, { enabled: !a.enabled });
    setBusy(false);
    if (result.ok) done(result.message);
    else setError(result.message);
  };
  return (
    <span className="inline-flex flex-col">
      <Switch on={a.enabled} label={`${a.name} enabled`} busy={busy} onFlip={flip} />
      {error && <span role="alert" className="mt-1 max-w-[10rem] text-xs text-bad">{error}</span>}
    </span>
  );
}

function Row({ a, edit, history, done }: {
  a: AutomationView; edit: () => void; history: () => void; done: (message: string) => void;
}) {
  const [tone, word] = STATUS[a.status];
  const last = a.last_run;
  return (
    <li className="flex flex-wrap items-center gap-4 px-4 py-3.5">
      <span aria-hidden className="grid h-11 w-11 shrink-0 place-items-center rounded-xl border border-cyan/50 bg-cyan/10 text-cyan shadow-[0_0_12px_rgba(0,191,255,0.3)]">
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={TILE} /></svg>
      </span>
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-center gap-2 font-display text-[16px] font-bold">
          {a.name}
          <Badge tone={tone}>{word}</Badge>
          {a.seeded && <Badge>built-in report</Badge>}
          {a.catch_up_pending && <Badge tone="violet">catch-up waiting</Badge>}
        </p>
        <p className="text-sm text-ink-dim">
          {a.describe} · {a.member_name}{a.workspace ? ` in ${a.workspace}` : ""}
        </p>
        <p className="mt-0.5 flex flex-wrap gap-x-3 text-xs text-ink-dim">
          <span>Next: <span className="whitespace-nowrap text-ink">{a.next_local || "-"}</span></span>
          <span>
            Last:{" "}
            {last ? (
              <span className={last.ok ? "text-ink" : "text-bad"}>{last.outcome_label}, {last.fired_local}</span>
            ) : (
              <span className="text-ink">never</span>
            )}
          </span>
          <span>Tell me: {NOTIFY_LABEL[a.notify]}</span>
        </p>
      </div>
      <span className="flex flex-wrap items-center gap-1.5">
        <Action label="Run now" done={done} run={() => change("POST", `/api/automations/${encodeURIComponent(a.id)}/run`)} />
        <button type="button" className={BUTTON} onClick={history}>History</button>
        <button type="button" className={BUTTON} onClick={edit}>Edit</button>
        {!a.seeded && (
          <Action label="Delete" confirm={`Delete "${a.name}"? Its history goes with it.`} done={done}
            run={() => change("DELETE", `/api/automations/${encodeURIComponent(a.id)}`)} />
        )}
        <Toggle a={a} done={done} />
      </span>
    </li>
  );
}

/** Automations: scheduled jobs for an employee in a workspace, with their runs and errors. */
export function Automations() {
  const { lastEvent } = useLive();
  const cue = lastEvent && /^(automation|task)\./.test(lastEvent.type) ? lastEvent.id : null;
  const { data, error, loading, reload } = useResource<AutomationsDoc>("/api/automations", cue, POLL_MS);
  const [editing, setEditing] = useState<string | null>(null); // "" is a new one, an id is an edit
  const [viewing, setViewing] = useState<string | null>(null);
  const [note, setNote] = useState("");

  const act = (message: string) => {
    setNote(message);
    reload();
  };
  const saved = (message: string) => {
    act(message);
    setEditing(null);
  };

  if (data && !data.available) {
    return <Card title="Automations are not set up"><Empty>Restart the service to turn automations on.</Empty></Card>;
  }
  const rows = data?.automations ?? [];
  const being = editing ? rows.find((a) => a.id === editing) : undefined;
  const watched = viewing ? rows.find((a) => a.id === viewing) : undefined;
  const active = rows.filter((a) => a.enabled && a.next_due_at);
  const next = [...active].sort((x, y) => x.next_due_at.localeCompare(y.next_due_at))[0];

  return (
    <>
      <OfficeBackdrop />
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-ink-dim">
            Jobs that run on a schedule for one employee in one workspace{data?.zone ? `, all times in ${data.zone}` : ""}. Nothing runs while everything is switched off.
          </p>
          <button className="btn-glow rounded-xl px-5 py-2.5 text-sm font-bold" onClick={() => setEditing("")}>+ New Automation</button>
        </div>
        {note && <p role="status" className="glass px-4 py-2 text-sm text-ok">{note}</p>}
        {error && <p role="alert" className="text-sm text-warn">Could not refresh: {error}</p>}
        {editing !== null && data && (
          <AutomationForm key={editing} doc={data} existing={being} done={saved} cancel={() => setEditing(null)} />
        )}
        <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,2.4fr)_minmax(0,1fr)]">
          {!data ? (
            <Card><Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty></Card>
          ) : rows.length ? (
            <ul className="glass divide-y divide-white/5 !p-0" style={{ background: "linear-gradient(160deg, #00BFFF26, #0b1a2e 60%)", boxShadow: "0 0 24px #00BFFF40, inset 0 0 28px #00BFFF14" }}>
              {rows.map((a) => (
                <Row key={a.id} a={a} edit={() => setEditing(a.id)} history={() => setViewing(a.id)} done={act} />
              ))}
            </ul>
          ) : (
            <Card><Empty>No automation yet. Add one and the employee gets the job at the time you set.</Empty></Card>
          )}
          {data && (
            <aside className="glass flex flex-col items-center justify-center gap-3 px-6 py-8 text-center" style={{ borderColor: "#895CFF8c", background: "linear-gradient(160deg, #895CFF40, #0b1a2e 65%)", boxShadow: "0 0 26px #895CFF55, inset 0 0 28px #895CFF1a" }}>
              <span aria-hidden className="grid h-20 w-20 place-items-center rounded-2xl bg-violet/60 shadow-[0_0_24px_rgba(137,92,255,0.5)]">
                <svg viewBox="0 0 24 24" className="h-9 w-9 text-white" fill="none" stroke="currentColor" strokeWidth="1.8"><path d={TILE} /></svg>
              </span>
              <p className="font-display text-2xl font-extrabold">{active.length} Active {active.length === 1 ? "Automation" : "Automations"}</p>
              <p className="text-sm text-ink-dim">{next ? `Next: ${next.name}, ${next.next_local}` : "Nothing is due"}</p>
            </aside>
          )}
        </div>
      </div>
      {watched && <HistoryDrawer automation={watched} close={() => setViewing(null)} />}
    </>
  );
}

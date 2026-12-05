import { useEffect, useRef, useState } from "react";
import { Action } from "../components/Action";
import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { ICON } from "./command/parts";
import { PillTabs } from "../components/PillTabs";
import { Switch } from "../components/Switch";
import { Card, Empty } from "../components/ui";
import { change } from "../lib/api";
import { CHANNEL_LABEL, DELIVER_LABEL } from "../lib/alarms";
import type { AlarmView, AlarmsDoc } from "../lib/alarms";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import { AlarmForm } from "./alarms/AlarmForm";
import { RingingList } from "./alarms/Ringing";

const POLL_MS = 30_000;

const TABS = [
  ["alarms", "Alarms"],
  ["schedules", "Schedules"],
  ["briefing", "Business Briefing"],
] as const;
type Tab = (typeof TABS)[number][0];

const TILE = "M12 7v5l3 2M12 21a8 8 0 100-16 8 8 0 000 16z";
const CALENDAR = "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4";

function Toggle({ alarm, done }: { alarm: AlarmView; done: (message: string) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const flip = async () => {
    if (busy) return;
    setBusy(true);
    setError("");
    const result = await change("POST", `/api/alarms/${encodeURIComponent(alarm.key)}/enabled`, { enabled: !alarm.enabled });
    setBusy(false);
    if (result.ok) done(result.message);
    else setError(result.message);
  };
  return (
    <span className="inline-flex flex-col">
      <Switch on={alarm.enabled} label={`${alarm.title} enabled`} busy={busy} onFlip={flip} />
      {error && <span role="alert" className="mt-1 max-w-[10rem] text-xs text-bad">{error}</span>}
    </span>
  );
}

/** The "..." menu: Edit and Delete. Opens on click or Enter, closes on Escape, a pick or a click outside. */
function RowMenu({ alarm, edit, done }: { alarm: AlarmView; edit: () => void; done: (message: string) => void }) {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  const box = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);
  const remove = async () => {
    setOpen(false);
    if (!window.confirm(`Delete "${alarm.title}"?`)) return;
    const r = await change("DELETE", `/api/alarms/${encodeURIComponent(alarm.key)}`);
    if (r.ok) done(r.message);
    else setError(r.message);
  };
  const item = "block w-full rounded-lg px-3 py-1.5 text-left text-sm hover:bg-white/10 focus:bg-white/10 focus:outline-none";
  return (
    <span
      ref={box}
      className="relative inline-flex flex-col"
      onKeyDown={(e) => {
        if (e.key === "Escape") setOpen(false);
      }}
    >
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`More actions for ${alarm.title}`}
        onClick={() => setOpen((v) => !v)}
        className="grid h-8 w-8 place-items-center rounded-lg border border-white/15 bg-white/5 text-lg leading-none hover:bg-white/10"
      >
        {"⋯"}
      </button>
      {open && (
        <span role="menu" className="glass absolute right-0 top-9 z-20 w-32 space-y-0.5 p-1.5">
          <button role="menuitem" className={item} autoFocus onClick={() => { setOpen(false); edit(); }}>Edit</button>
          {!alarm.seeded && <button role="menuitem" className={`${item} text-bad`} onClick={() => void remove()}>Delete</button>}
        </span>
      )}
      {error && <span role="alert" className="mt-1 max-w-[10rem] text-xs text-bad">{error}</span>}
    </span>
  );
}

function Row({ alarm, snooze, edit, done }: {
  alarm: AlarmView; snooze: number[]; edit: () => void; done: (message: string) => void;
}) {
  return (
    <li className="flex flex-wrap items-center gap-4 px-4 py-3.5">
      <span aria-hidden className="grid h-11 w-11 shrink-0 place-items-center rounded-xl border border-cyan/50 bg-cyan/10 text-cyan shadow-[0_0_12px_rgba(0,191,255,0.3)]">
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={TILE} /></svg>
      </span>
      <div className="min-w-0 flex-1">
        <p className="font-display text-[16px] font-bold">
          {alarm.title}
          {alarm.critical && <span className="ml-2 rounded-full bg-bad/15 px-2 py-0.5 align-middle text-[11px] font-semibold text-bad">critical</span>}
          {alarm.seeded && <span className="ml-2 rounded-full bg-white/5 px-2 py-0.5 align-middle text-[11px] font-semibold text-ink-dim">routine</span>}
        </p>
        <p className="text-sm text-ink-dim">{alarm.describe}</p>
        <p className="mt-0.5 flex flex-wrap gap-x-3 text-xs text-ink-dim">
          <span>{CHANNEL_LABEL[alarm.channel] ?? alarm.channel}{alarm.deliver && alarm.deliver !== "text" && alarm.channel.startsWith("telegram") ? ` · ${DELIVER_LABEL[alarm.deliver]}` : ""}</span>
          <span>Next: <span className="whitespace-nowrap text-ink">{alarm.enabled && alarm.next_local ? alarm.next_local : "-"}</span></span>
          <span>Last: <span className="whitespace-nowrap text-ink">{alarm.last_local || "never"}</span></span>
          {alarm.state === "snoozed" && <span className="text-warn">snoozed</span>}
        </p>
      </div>
      <span className="flex flex-wrap items-center gap-1.5">
        {alarm.ringing && snooze.map((m) => (
          <Action key={m} label={`Snooze ${m} min`} run={() => change("POST", `/api/alarms/${encodeURIComponent(alarm.key)}/snooze`, { minutes: m })} done={done} />
        ))}
        {alarm.ringing && (
          <Action label="Acknowledge" run={() => change("POST", `/api/alarms/${encodeURIComponent(alarm.key)}/acknowledge`)} done={done} />
        )}
        <RowMenu alarm={alarm} edit={edit} done={done} />
        <Toggle alarm={alarm} done={done} />
      </span>
    </li>
  );
}

/** Alarms & Scheduler: every alarm and routine trigger, what rings now, and the form to make one. */
export function Alarms() {
  const { lastEvent, overview } = useLive();
  const [tab, setTab] = useState<Tab>("alarms");
  const cue = lastEvent?.type.startsWith("alarm.") ? lastEvent.id : null;
  const { data, error, loading, reload } = useResource<AlarmsDoc>("/api/alarms", cue, POLL_MS);
  const [editing, setEditing] = useState<string | null>(null); // "" is a new alarm, a key is an edit
  const [note, setNote] = useState("");

  // A row action or the ringing list refreshes and says what happened; it leaves an open form alone.
  const act = (message: string) => {
    setNote(message);
    reload();
  };
  // Only the form's own save closes it.
  const saved = (message: string) => {
    act(message);
    setEditing(null);
  };

  const ringing = data ? data.alarms.filter((a) => a.ringing && a.enabled) : [];
  const being = editing ? data?.alarms.find((a) => a.key === editing) : undefined;
  const rows = data ? data.alarms.filter((a) => (tab === "briefing" ? a.kind === "briefing" : a.kind !== "briefing")) : [];
  const live = data ? data.alarms.filter((a) => a.enabled && a.next_due_at) : [];
  const next = [...live].sort((x, y) => x.next_due_at.localeCompare(y.next_due_at))[0];
  const triggers = overview?.triggers ?? [];

  return (
    <>
    <OfficeBackdrop />
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <PillTabs label="Alarms and scheduler" tabs={TABS} value={tab} onPick={setTab} />
        <button className="btn-glow rounded-xl px-5 py-2.5 text-sm font-bold" onClick={() => setEditing("")}>+ Create Alarm</button>
      </div>
      <p className="text-sm text-ink-dim">
        One-time and repeating alarms{data ? `, all times in ${data.zone}` : ""}. A critical alarm keeps going until you answer.
      </p>
      {note && <p role="status" className="glass px-4 py-2 text-sm text-ok">{note}</p>}
      {error && <p role="alert" className="text-sm text-warn">Could not refresh: {error}</p>}
      {ringing.length > 0 && data && <RingingList rows={ringing} snooze={data.snooze_minutes} done={act} />}
      {editing !== null && data && (
        <AlarmForm key={editing} zone={data.zone} existing={being} done={saved} cancel={() => setEditing(null)} />
      )}
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,2.4fr)_minmax(0,1fr)]">
        {tab === "schedules" ? (
          <Card icon={ICON.clock} accent="#00BFFF" title="Schedules">
            {triggers.length ? (
              <ul className="divide-y divide-white/5">
                {triggers.map((t) => (
                  <li key={t.key} className="flex flex-wrap items-center gap-4 py-3">
                    <span aria-hidden className="grid h-11 w-11 place-items-center rounded-xl border border-cyan/50 bg-cyan/10 text-cyan">
                      <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8"><path d={CALENDAR} /></svg>
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block font-display font-bold">{t.title}</span>
                      <span className="block text-sm text-ink-dim">{t.when}{t.next ? ` · next ${t.next}` : ""}</span>
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <Empty>No schedules are set up.</Empty>
            )}
          </Card>
        ) : !data ? (
          <Card><Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty></Card>
        ) : rows.length ? (
          <ul className="glass divide-y divide-white/5 !p-0" style={{ background: "linear-gradient(160deg, #00BFFF26, #0b1a2e 60%)", boxShadow: "0 0 24px #00BFFF40, inset 0 0 28px #00BFFF14" }}>
            {rows.map((a) => (
              <Row key={a.key} alarm={a} snooze={data.snooze_minutes} edit={() => setEditing(a.key)} done={act} />
            ))}
          </ul>
        ) : (
          <Card>
            <Empty>
              {tab === "briefing"
                ? "No business briefing yet. A briefing alarm shows up here."
                : "No alarm yet. Add one and it will go off at the time you set, even after a restart."}
            </Empty>
          </Card>
        )}
        {data && (
          <aside className="glass flex flex-col items-center justify-center gap-4 px-6 py-8 text-center" style={{ borderColor: "#895CFF8c", background: "linear-gradient(160deg, #895CFF40, #0b1a2e 65%)", boxShadow: "0 0 26px #895CFF55, inset 0 0 28px #895CFF1a" }}>
            <div aria-hidden className="relative h-28 w-28">
              <span className="absolute left-0 top-4 grid h-20 w-20 place-items-center rounded-2xl bg-violet/60 shadow-[0_0_24px_rgba(137,92,255,0.5)]">
                <svg viewBox="0 0 24 24" className="h-9 w-9 text-white" fill="none" stroke="currentColor" strokeWidth="1.8"><path d={CALENDAR} /></svg>
              </span>
              <span className="absolute right-0 top-0 grid h-20 w-20 place-items-center rounded-2xl bg-cyan/70 shadow-[0_0_24px_rgba(0,191,255,0.6)]">
                <svg viewBox="0 0 24 24" className="h-9 w-9 text-navy-950" fill="none" stroke="currentColor" strokeWidth="2"><path d={TILE} /></svg>
              </span>
            </div>
            <p className="font-display text-2xl font-extrabold">{live.length} Active {live.length === 1 ? "Alarm" : "Alarms"}</p>
            <p className="text-sm text-ink-dim">{next ? `Next: ${next.title}, ${next.next_local}` : "Nothing is due"}</p>
          </aside>
        )}
      </div>
    </div>
    </>
  );
}

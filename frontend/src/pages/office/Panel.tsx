import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ago } from "../../components/kit";
import { Person } from "../../components/Person";
import { Toast } from "../../components/Tabs";
import { Empty, Progress, describe } from "../../components/ui";
import { change } from "../../lib/api";
import { openChat } from "../../lib/talkTarget";
import { useLive } from "../../lib/live";
import { artOf, statusWord } from "../../lib/office";
import { useResource } from "../../lib/resource";
import { progressOf } from "../../lib/tasks";
import type { Board, Employee } from "../../lib/workTypes";
import { JobControls } from "../tasks/JobControls";
import { NewTask } from "../tasks/NewTask";
import { EnabledSwitch } from "../team/EnabledSwitch";
import type { Shown } from "./data";

/** One employee's details (shown in MemberModal), from the Team API; pause, resume and a new task go through the guarded endpoints. */
export function Panel({ member }: { member: Shown }) {
  const { overview } = useLive();
  const [bump, setBump] = useState(0);
  const [assigning, setAssigning] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const cue = `${overview?.last_event_id ?? 0}:${bump}`;
  const { data: e, error, loading } = useResource<Employee>(`/api/team/${encodeURIComponent(member.key)}`, cue, 30_000);
  const board = useResource<Board>(assigning ? "/api/tasks/board?project=all" : null, bump);

  const noteTimer = useRef(0);
  useEffect(() => () => window.clearTimeout(noteTimer.current), []);
  const tell = (n: { ok: boolean; text: string }) => {
    window.clearTimeout(noteTimer.current);
    setNote(n);
    noteTimer.current = window.setTimeout(() => setNote(null), 5000);
  };

  const hold = async (verb: "pause" | "resume") => {
    if (verb === "pause" && !window.confirm(`Pause all of ${member.name}'s open work?`)) return;
    setBusy(true);
    const result = await change("POST", `/api/team/${encodeURIComponent(member.key)}/${verb}`);
    setBusy(false);
    tell({ ok: result.ok, text: result.message });
    setBump((n) => n + 1);
  };

  const rows = e?.log.slice(0, 3) ?? [];
  const { word, colour } = statusWord(member.key, member.pose);
  const icon = (type: string) => (type.startsWith("task.completed") || type.includes("completed") ? ["#20D98A", "✓"] : type.includes("failed") || type.includes("blocked") ? ["#FF4D5E", "!"] : type.includes("approval") ? ["#FFB547", "!"] : ["#2D7BFF", "</>"]);
  return (
    <section className="flex h-full flex-col tracking-[-0.02em] rounded-[14px] border border-cyan/40 bg-[#0a1b30]/80 px-[14px] pb-[12px] pt-[10px] shadow-[inset_0_0_26px_rgba(0,191,255,0.08)]" aria-label={`${member.name} details`}>
      <header className="flex items-center gap-[10px] border-b border-white/10 pb-[9px]">
        <span className="shrink-0 [&>*]:!h-[55px] [&>*]:!w-[55px]"><Person name={member.name} initials={member.initials} colour={member.colour} photo={member.photo || artOf("office", member.key)} size="lg" /></span>
        <div className="min-w-0 flex-1">
          <h3 className="truncate font-display text-[15.5px] font-bold leading-tight">{member.title}</h3>
          <p className="truncate text-[12px] text-ink-dim">{member.name}</p>
        </div>
        <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full border px-[8px] py-[2px] text-[11.5px] font-semibold" style={{ borderColor: `${colour}99`, background: `${colour}26`, color: colour }}>
          <span className="h-[7px] w-[7px] rounded-full bg-current" />{word.charAt(0) + word.slice(1).toLowerCase()}
        </span>
      </header>

      {!e ? (
        <Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty>
      ) : (
        <>
          <dl className="grid grid-cols-[88px_1fr] gap-x-2 gap-y-[6px] border-b border-white/10 py-[9px] text-[12.5px] leading-snug">
            <dt className="text-ink/80">Working :</dt>
            <dd className="flex items-center gap-2">
              <EnabledSwitch who={e} enabled={e.enabled !== false} report={tell} after={() => setBump((n) => n + 1)} />
              {e.enabled === false && e.disabled_reason && <span className="truncate text-[11px] text-ink-dim">{e.disabled_reason}</span>}
            </dd>
            <dt className="text-ink/80">Workspace :</dt>
            <dd className="truncate" title={e.workspaces.map((w) => w.name).join(", ")}>{e.workspaces.length ? e.workspaces.map((w) => w.name).join(", ") : "-"}</dd>
            <dt className="text-ink/80">Current Task :</dt>
            <dd className="line-clamp-2">{e.current ? e.current.title : e.doing || "Nothing right now"}</dd>
            <dt className="text-ink/80">Progress :</dt>
            <dd className="flex items-center gap-2">
              {e.current ? (
                <>
                  <Progress value={progressOf(e.current)} tone="#19d3ff" />
                  <span className="w-9 shrink-0 text-right font-semibold">{progressOf(e.current)}%</span>
                </>
              ) : "-"}
            </dd>
          </dl>
          {e.current && <div className="pt-[6px]"><JobControls job={e.current} report={tell} after={() => setBump((n) => n + 1)} /></div>}
          <div className="flex gap-2 border-b border-white/10 py-[9px] text-[12.5px]">
            <p className="w-[80px] shrink-0 pt-[3px] text-ink/80">Skills :</p>
            <ul className="flex max-h-[46px] flex-wrap gap-[5px] overflow-hidden">
              {e.tools.slice(0, 7).map((t) => <li key={t} className="rounded-full border border-cyan/30 bg-white/5 px-[8px] py-[2px] text-[10.5px]">{t}</li>)}
              {e.tools.length === 0 && <li className="text-xs text-ink-dim">No tools listed.</li>}
            </ul>
          </div>
          <div className="min-h-0 flex-1 pt-[8px]">
            <p className="mb-[4px] font-display text-[14px] font-bold">Recent Activity</p>
            {rows.length === 0 ? <p className="text-xs text-ink-dim">No recorded activity yet.</p> : (
              <ul className="divide-y divide-white/10">
                {rows.map((ev) => {
                  const [bg, glyph] = icon(ev.type);
                  return (
                    <li key={ev.id} className="flex items-center gap-[9px] py-[5px] text-[12px]">
                      <span aria-hidden className="grid h-[20px] w-[20px] shrink-0 place-items-center rounded-full text-[9px] font-bold text-white" style={{ background: bg }}>{glyph}</span>
                      <span className="min-w-0 flex-1 truncate">{describe(ev.type, ev.data)}</span>
                      <span className="shrink-0 text-ink-dim">{ago(ev.at)}</span>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          <button type="button" className="mt-[6px] rounded-[10px] border border-cyan/60 bg-cyan/10 px-2 py-[7px] text-[12px] font-semibold text-cyan hover:bg-cyan/20" onClick={() => openChat(member.key)}>Message {member.name.split(" ")[0]}</button>
          <div className="grid grid-cols-3 gap-2 pt-[6px]">
            <button type="button" className="btn-glow whitespace-nowrap rounded-[10px] px-1 py-[8px] text-[11.5px] font-bold" onClick={() => setAssigning((on) => !on)}>+ Assign Task</button>
            <Link className="rounded-[10px] border border-cyan/40 bg-[#0b1a2e] px-2 py-[8px] text-center text-[12px] font-semibold hover:bg-white/10" to={`/team/${encodeURIComponent(member.key)}`}>View Logs</Link>
            {e.stopped.length > 0 ? (
              <button type="button" className="rounded-[10px] border border-cyan/40 bg-[#0b1a2e] px-2 py-[8px] text-[12px] font-semibold hover:bg-white/10 disabled:opacity-40" disabled={busy} onClick={() => void hold("resume")}>Resume</button>
            ) : (
              <button type="button" className="rounded-[10px] border border-cyan/40 bg-[#0b1a2e] px-2 py-[8px] text-[12px] font-semibold hover:bg-white/10 disabled:opacity-40" disabled={busy} onClick={() => void hold("pause")}>Pause</button>
            )}
          </div>

          {assigning && (
            <div className="scroll mt-2 max-h-[280px] overflow-y-auto">
              {board.data ? (
                <NewTask
                  board={board.data}
                  prefill={{ member: member.key }}
                  onClose={() => setAssigning(false)}
                  onDone={(text) => {
                    tell({ ok: true, text });
                    setAssigning(false);
                    setBump((n) => n + 1);
                  }}
                />
              ) : (
                <Empty>{board.error ? "Could not load the task form." : "Loading..."}</Empty>
              )}
            </div>
          )}
        </>
      )}
      <Toast note={note} />
    </section>
  );
}

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { BUTTON, BUTTON_PRIMARY, Table, stamp } from "../../components/kit";
import { Face } from "../../components/Face";
import { Toast } from "../../components/Tabs";
import { Badge, Card, Empty, clock, describe } from "../../components/ui";
import { change } from "../../lib/api";
import { openChat } from "../../lib/talkTarget";
import { tint } from "../../lib/tint";
import { useLive } from "../../lib/live";
import { useZone } from "../../lib/zone";
import { useResource } from "../../lib/resource";
import { PRIORITY_TONE, STATUS_TONE, STATUS_WORD } from "../../lib/tasks";
import type { Employee as EmployeeData } from "../../lib/workTypes";
import { WorkspaceBadge } from "../tasks/JobCard";
import { EnabledSwitch } from "./EnabledSwitch";
import { EmployeeStats, StateChip, WorkspaceChips } from "./parts";

/** One employee: who they are, what they can use, what they have done, and a hand on their queue. */
export function Employee({ id }: { id: string }) {
  const { overview } = useLive();
  const [bump, setBump] = useState(0);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState("");
  const cue = `${overview?.last_event_id ?? 0}:${bump}`;
  const { data: e, error, loading } = useResource<EmployeeData>(`/api/team/${encodeURIComponent(id)}`, cue, 30_000);
  const zone = useZone();

  useEffect(() => {
    if (!note) return;
    const timer = window.setTimeout(() => setNote(null), 5000);
    return () => window.clearTimeout(timer);
  }, [note]);

  if (!e) {
    return (
      <Card title="Employee">
        <Empty>{loading ? "Loading..." : error.includes("404") ? "There is nobody by that name on the team." : `${error || "Could not load."} Try again shortly.`}</Empty>
        <Link className="text-sm text-cyan underline" to="/team">Back to the team</Link>
      </Card>
    );
  }

  const hold = async (verb: "pause" | "resume") => {
    if (verb === "pause" && !window.confirm(`Pause all of ${e.name}'s open work?`)) return;
    setBusy(verb);
    const result = await change("POST", `/api/team/${encodeURIComponent(e.key)}/${verb}`);
    setBusy("");
    setNote({ ok: result.ok, text: result.message });
    setBump((n) => n + 1);
  };

  return (
    <div className="space-y-4">
      <p className="text-sm"><Link className="text-cyan underline" to="/team">Team</Link> <span className="text-ink-dim">/ {e.name}</span></p>
      <div className="glass flex flex-wrap items-center gap-6 p-6" style={tint(e.colour || "#00BFFF")}>
        <span className="rounded-full p-1" style={{ background: `linear-gradient(145deg, ${e.colour || "#00BFFF"}, #895CFF)`, boxShadow: `0 0 26px ${e.colour || "#00BFFF"}99` }}>
          <Face who={e} photo={e.photo} size="hero" />
        </span>
        <div className="min-w-0 flex-1">
          <h1 className="font-display text-3xl font-extrabold">{e.name}</h1>
          <p className="text-base text-cyan/90">{e.title}</p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <StateChip state={e.state} />
            <WorkspaceChips items={e.workspaces} />
            {e.key !== "chief" && <EnabledSwitch who={e} enabled={e.enabled !== false} report={setNote} after={() => setBump((n) => n + 1)} />}
          </div>
          {e.enabled === false && <p className="mt-1 text-xs text-[#8FA6FF]">Switched off{e.disabled_reason ? `: ${e.disabled_reason}` : ""}. No new work reaches them; queued work waits.</p>}
          <p className="mt-2 text-sm">{e.current ? `Working on: ${e.current.title}` : e.doing || "Nothing right now"}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button className={BUTTON_PRIMARY} onClick={() => openChat(e.key)}>Message</button>
          <Link className={BUTTON} to={`/tasks?new=1&member=${encodeURIComponent(e.key)}`}>Assign task</Link>
          <button className={BUTTON} disabled={Boolean(busy)} onClick={() => void hold("pause")}>Pause all work</button>
          <button className={BUTTON} disabled={Boolean(busy)} onClick={() => void hold("resume")}>Resume all work</button>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Performance"><EmployeeStats m={e} /></Card>
        <Card title="Models" aside={<Link className="text-xs text-cyan underline" to="/ai?tab=agents">AI Control Center</Link>}>
          {e.models.length === 0 ? (
            <Empty>No model list of their own: they use the default model.</Empty>
          ) : (
            <ol className="space-y-1.5 text-sm">
              {e.models.map((m, i) => (
                <li key={m.ref}><span className="text-ink-dim">{i === 0 ? "primary" : `fallback ${i}`}</span> {m.provider} / {m.model}</li>
              ))}
            </ol>
          )}
        </Card>
        <Card title="Skills and tools">
          <ul className="flex flex-wrap gap-1.5">
            {e.tools.map((t) => <li key={t} className="rounded-md bg-white/5 px-2 py-0.5 font-mono text-[11px]">{t}</li>)}
          </ul>
          <p className="mt-3 line-clamp-4 text-xs text-ink-dim" title={e.brief}>{e.brief}</p>
        </Card>
      </div>

      <Card title="Task history" aside={<span className="text-xs text-ink-dim">newest {e.history.length}</span>}>
        {e.history.length === 0 ? <Empty>No tasks yet.</Empty> : (
          <Table heads={["Task", "Workspace", "Status", "Priority", "Created"]}>
            {e.history.map((j) => (
              <tr key={j.id}>
                <td className="max-w-[22rem] px-2 py-2"><Link className="line-clamp-2 font-semibold hover:text-cyan" to={`/tasks?job=${encodeURIComponent(j.id)}`}>{j.title}</Link></td>
                <td className="px-2 py-2"><WorkspaceBadge job={j} /></td>
                <td className="px-2 py-2"><Badge tone={STATUS_TONE[j.status]}>{STATUS_WORD[j.status] ?? j.status}</Badge></td>
                <td className="px-2 py-2"><Badge tone={PRIORITY_TONE[j.priority]}>{j.priority}</Badge></td>
                <td className="whitespace-nowrap px-2 py-2 text-ink-dim">{stamp(j.created_at, zone)}</td>
              </tr>
            ))}
          </Table>
        )}
      </Card>

      <Card title="Execution log" aside={<span className="text-xs text-ink-dim">from the event log</span>}>
        {e.log.length === 0 ? <Empty>No recorded activity yet.</Empty> : (
          <ul className="scroll max-h-96 space-y-1.5 overflow-y-auto pr-1">
            {e.log.map((ev) => (
              <li key={ev.id} className="flex gap-2 text-xs">
                <span className="w-10 shrink-0 text-ink-dim">{clock(ev.at, zone)}</span>
                <span className="text-ink-dim">{describe(ev.type, ev.data)}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Toast note={note} />
    </div>
  );
}

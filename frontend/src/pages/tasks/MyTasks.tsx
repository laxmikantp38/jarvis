import { useState } from "react";
import { Form } from "../../components/Form";
import { BUTTON, FIELD, ago } from "../../components/kit";
import { Badge, Card, Empty } from "../../components/ui";
import { change } from "../../lib/api";
import { useLive } from "../../lib/live";
import { useResource } from "../../lib/resource";
import { workspaceColour } from "../../lib/tasks";
import type { OwnerTasks } from "../../lib/workTypes";
import type { Report } from "./JobControls";

/** The owner's own to-do list: add, mark done, drop. Not the team's work. */
export function MyTasks({ report }: { report: Report }) {
  const { project } = useLive();
  const { data, error, loading, reload } = useResource<OwnerTasks>(`/api/owner-tasks?project=${encodeURIComponent(project)}`);
  const [title, setTitle] = useState("");
  const [pick, setPick] = useState("");
  const [busy, setBusy] = useState("");
  const projects = data?.projects ?? [];
  const chosen = pick || (project !== "all" ? project : projects[0]?.key ?? "");

  const settle = async (id: string, verb: "done" | "drop") => {
    setBusy(id);
    const result = await change("POST", `/api/owner-tasks/${encodeURIComponent(id)}/${verb}`);
    setBusy("");
    report({ ok: result.ok, text: result.message });
    reload();
  };

  return (
    <div className="space-y-4">
      <Card title="Add to my list">
        <Form
          label="Add"
          submit={() => change("POST", "/api/owner-tasks", { title, project: chosen })}
          reset={() => setTitle("")}
          onDone={(message) => {
            report({ ok: true, text: message });
            reload();
          }}
        >
          <input className={`${FIELD} min-w-[16rem] flex-1`} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Something only you can do" aria-label="Task title" />
          <select className={FIELD} value={chosen} onChange={(e) => setPick(e.target.value)} aria-label="Project">
            {projects.map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}
          </select>
        </Form>
      </Card>
      <Card title="My tasks" aside={<span className="text-xs text-ink-dim">{data ? `${data.tasks.length} open` : ""}</span>}>
        {!data ? (
          <Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty>
        ) : data.tasks.length === 0 ? (
          <Empty>Nothing on your list. Add something above, or send "task railzy: fix the signup handler" to the assistant.</Empty>
        ) : (
          <ul className="divide-y divide-white/5">
            {data.tasks.map((t) => (
              <li key={t.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-sm">
                <span className="min-w-0 flex-1 font-semibold">{t.title}</span>
                <span className="rounded-full px-2 py-0.5 text-[11px] font-semibold" style={{ background: `${workspaceColour(t.project)}26`, color: workspaceColour(t.project) }}>{t.project_name || t.project}</span>
                <Badge tone="dim">{t.attention}</Badge>
                <span className="text-xs text-ink-dim">{ago(t.created_at)}</span>
                <button className={BUTTON} disabled={busy === t.id} onClick={() => void settle(t.id, "done")}>Done</button>
                <button className={BUTTON} disabled={busy === t.id} onClick={() => void settle(t.id, "drop")}>Drop</button>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

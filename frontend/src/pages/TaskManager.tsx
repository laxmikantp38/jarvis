import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { PillTabs } from "../components/PillTabs";
import { Toast } from "../components/Tabs";
import { Empty, Card } from "../components/ui";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import type { Board } from "../lib/workTypes";
import { Drawer } from "./tasks/Drawer";
import { Kanban } from "./tasks/Kanban";
import type { Report } from "./tasks/JobControls";
import { MyTasks } from "./tasks/MyTasks";
import { NewTask } from "./tasks/NewTask";
import { ListView, Timeline, Workload } from "./tasks/Views";

const TABS = [
  ["kanban", "Kanban"],
  ["list", "List"],
  ["timeline", "Timeline"],
  ["workload", "Workload"],
  ["mine", "My tasks"],
] as const;
type Tab = (typeof TABS)[number][0];
const TOAST_MS = 5000;

function isTab(value: string | null): value is Tab {
  return TABS.some(([id]) => id === value);
}

export function TaskManager() {
  const [params, setParams] = useSearchParams();
  const { project, setProject, workspaces, overview } = useLive();
  const asked = params.get("tab");
  const tab: Tab = isTab(asked) ? asked : "kanban";
  const jobId = params.get("job") ?? "";
  const creating = params.get("new") === "1";
  const [bump, setBump] = useState(0);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);

  // The overview reloads (debounced) on every event, so its newest event id is the cue to read the board again.
  const cue = `${overview?.last_event_id ?? 0}:${bump}`;
  const { data: board, error, loading } = useResource<Board>(`/api/tasks/board?project=${encodeURIComponent(project)}`, cue, 30_000);

  useEffect(() => {
    if (!note) return;
    const timer = window.setTimeout(() => setNote(null), TOAST_MS);
    return () => window.clearTimeout(timer);
  }, [note]);

  const patch = useCallback(
    (changes: Record<string, string | null>) =>
      setParams((now) => {
        const next = new URLSearchParams(now);
        for (const [k, v] of Object.entries(changes)) {
          if (v) next.set(k, v);
          else next.delete(k);
        }
        return next;
      }, { replace: true }),
    [setParams],
  );
  const report: Report = useCallback((n) => setNote(n), []);
  const after = useCallback(() => setBump((n) => n + 1), []);
  const open = useCallback((id: string) => patch({ job: id }), [patch]);
  const closeDrawer = useCallback(() => patch({ job: null }), [patch]);

  const shared = board ? { board, open, report, after } : null;
  return (
    <div className="space-y-4">
      <OfficeBackdrop />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <PillTabs label="Task Manager" tabs={TABS} value={tab} onPick={(id) => patch({ tab: id === "kanban" ? null : id })} />
        <div className="flex items-center gap-3">
          <select
            aria-label="Project"
            value={project}
            onChange={(e) => setProject(e.target.value)}
            className="rounded-xl border border-cyan/40 bg-navy-900/70 px-4 py-2 text-sm font-semibold text-ink focus:outline-none"
          >
            <option value="all">All Projects</option>
            {(workspaces ?? []).map((w) => <option key={w.key} value={w.key}>{w.name}</option>)}
          </select>
          {tab !== "mine" && (
            <button className="btn-glow rounded-xl px-4 py-2 text-sm font-bold" onClick={() => patch({ new: creating ? null : "1" })}>+ New task</button>
          )}
        </div>
      </div>

      {creating && board && tab !== "mine" && (
        <NewTask
          board={board}
          prefill={{ member: params.get("member") ?? undefined, project: params.get("workspace") ?? undefined }}
          onDone={(message) => {
            setNote({ ok: true, text: message });
            patch({ new: null, member: null, workspace: null });
            after();
          }}
          onClose={() => patch({ new: null, member: null, workspace: null })}
        />
      )}

      {tab === "mine" ? (
        <MyTasks report={report} />
      ) : !shared ? (
        <Card title="Task Manager">
          <Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty>
        </Card>
      ) : (
        <>
          {error && <p role="alert" className="text-sm text-warn">Could not refresh: {error}</p>}
          {tab === "kanban" && <Kanban {...shared} />}
          {tab === "list" && <ListView {...shared} />}
          {tab === "timeline" && <Timeline board={shared.board} open={open} />}
          {tab === "workload" && <Workload board={shared.board} />}
        </>
      )}

      {jobId && (
        <Drawer
          id={jobId}
          zone={board?.zone ?? "UTC"}
          cue={cue}
          close={closeDrawer}
          pick={open}
          report={report}
          after={after}
        />
      )}
      <Toast note={note} />
    </div>
  );
}

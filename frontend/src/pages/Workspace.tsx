import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { Brand } from "../components/Brand";
import { PillTabs } from "../components/PillTabs";
import { Note, PageHead, Unavailable } from "../components/workspace";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import { changeCue } from "../lib/workspaces";
import { useZone } from "../lib/zone";
import type { WorkspaceDoc } from "../lib/workspaceTypes";
import { Activity } from "./workspace/Activity";
import { Analytics } from "./workspace/Analytics";
import { Files } from "./workspace/Files";
import { Memory } from "./workspace/Memory";
import { Overview } from "./workspace/Overview";
import { Settings } from "./workspace/Settings";
import { Tasks } from "./workspace/Tasks";

const TABS = [
  ["overview", "Overview"],
  ["activity", "Activity"],
  ["tasks", "Tasks"],
  ["files", "Files & assets"],
  ["memory", "Memory"],
  ["analytics", "Analytics"],
  ["settings", "Settings"],
] as const;
type Tab = (typeof TABS)[number][0];

const isTab = (value: string | null): value is Tab => TABS.some(([id]) => id === value);

/** One workspace: its overview, activity, tasks, files, memory, analytics and settings. */
export function Workspace() {
  const { key = "" } = useParams();
  // Keyed on the workspace, so its memory page and note never carry over to another one.
  return <WorkspacePage key={key} workspaceKey={key} />;
}

const MEMORY_EVENTS = ["project.memory_added", "project.memory_removed", "project.memory_pinned"];

function WorkspacePage({ workspaceKey: key }: { workspaceKey: string }) {
  const [params, setParams] = useSearchParams();
  const asked = params.get("tab");
  const tab: Tab = isTab(asked) ? asked : "overview";
  const { lastEvent } = useLive();
  const [offset, setOffset] = useState(0);
  const [note, setNote] = useState("");
  const cue = lastEvent?.project === key ? changeCue(lastEvent, MEMORY_EVENTS) : null;
  const doc = useResource<WorkspaceDoc>(`/api/workspaces/${encodeURIComponent(key)}?offset=${offset}`, cue, 30_000);
  const zone = useZone();

  const done = (message: string) => {
    setNote(message);
    doc.reload();
  };

  if (doc.error && !doc.data) return <Unavailable what="This workspace" error={doc.error} />;
  const data = doc.data;
  return (
    <>
    <OfficeBackdrop />
    <div className="space-y-4">
      <PageHead
        title={data?.project.name ?? "Workspace"}
        sub={data?.project.objective ?? "Loading..."}
        aside={data && <Brand space={key} name={data.project.name} size={64} />}
      />
      <PillTabs tabs={TABS} value={tab} label="Workspace" onPick={(id) => { setNote(""); setParams({ tab: id }, { replace: true }); }} />
      <Note text={note} />
      {doc.error && data && <p role="alert" className="text-sm text-warn">Could not refresh: {doc.error}</p>}
      {!data && <p className="text-sm text-ink-dim">Loading...</p>}
      {data && tab === "overview" && <Overview doc={data} />}
      {data && tab === "activity" && <Activity doc={data} zone={zone} />}
      {data && tab === "tasks" && <Tasks doc={data} zone={zone} done={done} />}
      {data && tab === "files" && <Files doc={data} zone={zone} />}
      {data && tab === "memory" && <Memory doc={data} done={done} offset={offset} setOffset={setOffset} />}
      {tab === "analytics" && <Analytics workspaceKey={key} />}
      {data && tab === "settings" && <Settings doc={data} done={done} />}
    </div>
    </>
  );
}

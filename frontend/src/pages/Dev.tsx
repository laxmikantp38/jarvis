import { useState } from "react";
import { BUTTON, ago } from "../components/kit";
import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { PillTabs } from "../components/PillTabs";
import { Card, Empty, Kpi } from "../components/ui";
import { devUrl, summarise } from "../lib/dev";
import type { DevDoc } from "../lib/dev";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import { Commits, DevOverview } from "./dev/Overview";
import { RepoCard } from "./dev/RepoCard";

const POLL_MS = 60_000;
const TABS = [
  ["overview", "Overview"],
  ["commits", "Commits"],
  ["repos", "Repositories"],
] as const;
type Tab = (typeof TABS)[number][0];

/** Development Center: each configured repository, read-only, and two jobs to ask the team for. */
export function Dev() {
  const { project, lastEvent, refresh } = useLive();
  // A started or finished job is the cue to read again; the server keeps a repository's state for 15 seconds.
  const cue = lastEvent && lastEvent.type.startsWith("task.") ? lastEvent.id : null;
  const { data, error, loading, reload } = useResource<DevDoc>(devUrl(project), cue, POLL_MS);
  const [note, setNote] = useState("");
  const [tab, setTab] = useState<Tab>("overview");

  const done = (message: string) => {
    setNote(message);
    refresh();
    reload();
  };

  if (!data) {
    return (
      <div className="space-y-4">
        <OfficeBackdrop />
        <Card><Empty>{loading ? "Reading the repositories..." : `${error || "Could not load."} Try again shortly.`}</Empty></Card>
      </div>
    );
  }
  const sum = summarise(data.repos);
  return (
    <div className="space-y-4">
      <OfficeBackdrop />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <PillTabs label="Development Center" tabs={TABS} value={tab} onPick={setTab} />
        <button className={BUTTON} onClick={reload}>Refresh</button>
      </div>
      {note && <p role="status" className="glass px-4 py-2 text-sm text-ok">{note}</p>}
      {error && <p role="alert" className="text-sm text-warn">Could not refresh: {error}</p>}
      {tab === "overview" && <DevOverview repos={data.repos} done={done} />}
      {tab === "commits" && <Commits repos={data.repos} />}
      {tab === "repos" && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Kpi label="Repositories" value={sum.repos} hint={sum.broken ? `${sum.broken} cannot be read` : "all readable"} tone="#00BFFF" />
            <Kpi label="Uncommitted changes" value={sum.changes} tone="#FFB547" />
            <Kpi label="Open dev and QA jobs" value={sum.open} tone="#895CFF" />
            <Kpi
              label="Latest run"
              value={sum.lastRun ? (sum.lastRun.status === "failed" ? "Failed" : "Finished") : "-"}
              hint={sum.lastRun ? `${sum.lastRun.title} · ${ago(sum.lastRun.finished_at)}` : "no QA or test run yet"}
              tone={sum.lastRun?.status === "failed" ? "#FF4D5E" : "#20D98A"}
            />
          </div>
          {data.repos.length ? (
            <div className="grid gap-4 xl:grid-cols-2">
              {data.repos.map((r) => <RepoCard key={r.key} repo={r} done={done} />)}
            </div>
          ) : (
            <Card><Empty>No repository is configured for this workspace.</Empty></Card>
          )}
        </>
      )}
    </div>
  );
}

import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { Brand } from "../components/Brand";
import { Link } from "react-router-dom";
import { Badge, Card, Empty, Kpi } from "../components/ui";
import { HealthLine, PageHead, Unavailable, WorkspaceDot } from "../components/workspace";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import { changeCue, colourOf } from "../lib/workspaces";
import type { WorkspaceSummary } from "../lib/workspaceTypes";

/** All the workspaces at once, narrowed to the one the selector names. */
export function Workspaces() {
  const { project, lastEvent } = useLive();
  const { data, error } = useResource<{ workspaces: WorkspaceSummary[] }>("/api/workspaces", changeCue(lastEvent), 60_000);
  if (error && !data) return <Unavailable what="The workspace overview" error={error} />;
  const all = data?.workspaces ?? [];
  const shown = project === "all" ? all : all.filter((w) => w.key === project);
  const sum = (pick: (w: WorkspaceSummary) => number) => shown.reduce((n, w) => n + pick(w), 0);
  return (
    <>
    <OfficeBackdrop />
    <div className="space-y-4">
      <PageHead title="Workspace Overview" sub="Every workspace at a glance: its site, its work and its accounts." />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="Workspaces" value={shown.length} tone="#00BFFF" />
        <Kpi label="Open work" value={sum((w) => w.counts?.open ?? 0)} tone="#FFB547" />
        <Kpi label="In progress" value={sum((w) => w.counts?.in_progress ?? 0)} tone="#895CFF" />
        <Kpi label="Completed" value={sum((w) => w.counts?.completed ?? 0)} tone="#20D98A" />
      </div>
      {!data && <p className="text-sm text-ink-dim">Loading...</p>}
      {data && shown.length === 0 && <Card><Empty>No workspace matches the selection.</Empty></Card>}
      <div className="grid gap-4 lg:grid-cols-2">
        {shown.map((w) => {
          const connected = w.social_accounts.filter((a) => a.connected).length;
          return (
            <Card key={w.key} accent={colourOf(w.key)} title={<span className="flex items-center gap-3"><Brand space={w.key} name={w.name} size={44} />{w.name}</span>} aside={<Badge tone={w.division === "personal" ? "violet" : "cyan"}>{w.division}</Badge>}>
              <p className="text-sm text-ink-dim">{w.summary || w.objective}</p>
              <dl className="mt-3 space-y-1.5 text-sm">
                <div className="flex justify-between gap-3"><dt className="text-ink-dim">Site</dt>
                  <dd>{w.site ? <a className="text-cyan underline" href={w.site} target="_blank" rel="noreferrer">{w.site.replace(/^https?:\/\//, "")}</a> : "No site"}</dd></div>
                <div className="flex justify-between gap-3"><dt className="text-ink-dim">Health</dt><dd><HealthLine health={w.health} /></dd></div>
                <div className="flex justify-between gap-3"><dt className="text-ink-dim">Work</dt>
                  <dd>{w.counts?.open ?? 0} open · {w.counts?.in_progress ?? 0} in progress · {w.counts?.completed ?? 0} done</dd></div>
                <div className="flex justify-between gap-3"><dt className="text-ink-dim">Social accounts</dt>
                  <dd>{w.social_accounts.length ? `${connected} of ${w.social_accounts.length} connected` : "none registered"}</dd></div>
              </dl>
              <div className="mt-4 flex items-center justify-between">
                <WorkspaceDot workspace={w.key} name={w.key} />
                <Link to={`/w/${w.key}`} className="rounded-lg px-3 py-1.5 text-sm font-semibold hover:brightness-125" style={{ background: `${colourOf(w.key)}26`, color: colourOf(w.key) }}>
                  Open workspace
                </Link>
              </div>
            </Card>
          );
        })}
      </div>
    </div>
    </>
  );
}

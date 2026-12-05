import { useState } from "react";
import { Link } from "react-router-dom";
import { Brand } from "../components/Brand";
import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { PillTabs } from "../components/PillTabs";
import { Badge, Card, Empty, Progress, StatusChip } from "../components/ui";
import { Unavailable } from "../components/workspace";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import type { WorkspaceSummary } from "../lib/workspaceTypes";
import { tint } from "../lib/tint";
import { colourOf } from "../lib/workspaces";

/** A count tile of the project card: a tinted glass box with a glowing edge and a bold number. */
function Count({ label, value, tone }: { label: string; value: number; tone: string }) {
  return (
    <div className="rounded-xl border py-3" style={tint(tone)}>
      <dt className="text-sm text-ink/85">{label}</dt>
      <dd className="font-display text-3xl font-extrabold">{value}</dd>
    </div>
  );
}


/** Every project, the four workspaces and the plain ones, narrowed by the selector. */
export function Projects() {
  const { project, overview, checks } = useLive();
  const { data, error } = useResource<{ projects: WorkspaceSummary[] }>("/api/projects?all=1", null, 60_000);
  const [group, setGroup] = useState("all");
  if (error && !data) return <Unavailable what="The project list" error={error} />;
  const scoped = (data?.projects ?? []).filter((p) => project === "all" || p.key === project);
  const counts = new Map((overview?.project_cards ?? []).map((c) => [c.key, c]));
  const check = new Map(checks.map((c) => [c.key, c]));
  const spaces = scoped.filter((p) => p.workspace);
  const rows = scoped.filter((p) => group === "all" || p.key === group);
  return (
    <div className="space-y-5">
      <OfficeBackdrop />
      <PillTabs label="Projects" tabs={[["all", `All Projects (${scoped.length})`] as const, ...spaces.map((p) => [p.key, p.name] as const)]} value={group} onPick={setGroup} />
      {!data ? (
        <Card><p className="text-sm text-ink-dim">Loading...</p></Card>
      ) : rows.length === 0 ? (
        <Card><Empty>No project matches the selection.</Empty></Card>
      ) : (
        <ul className="grid items-start gap-5 md:grid-cols-2 2xl:grid-cols-3">
          {rows.map((p) => {
            const c = counts.get(p.key);
            const total = c ? c.open + c.completed : 0;
            const done = total ? Math.round((c!.completed / total) * 100) : 0;
            const site = check.get(p.key);
            const tone = colourOf(p.key);
            return (
              <li key={p.key}>
                <article
                  className="glass flex h-full flex-col p-5"
                  aria-label={p.name}
                  style={tint(tone)}
                >
                  <div className="flex items-start gap-4">
                    <Brand space={p.key} name={p.name} size={104} />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-start justify-between gap-2">
                        <h2 className="font-display text-2xl font-extrabold">{p.name}</h2>
                        {site ? (
                          <StatusChip tone={site.ok ? "ok" : "bad"}>{site.ok ? "Healthy" : "Down"}</StatusChip>
                        ) : (
                          <Badge>{p.status === "not-yet-formed" ? "Not formed yet" : p.status}</Badge>
                        )}
                      </div>
                      <p className="mt-1 text-sm text-ink-dim">{p.objective}</p>
                      {c && (
                        <div className="mt-3 flex items-center gap-3">
                          <Progress value={done} />
                          <span className="font-display text-2xl font-extrabold">{done}%</span>
                        </div>
                      )}
                    </div>
                  </div>
                  {c ? (
                    <dl className="mt-5 grid grid-cols-3 gap-3 text-center">
                      <Count label="Active Tasks" value={c.open} tone="#00BFFF" />
                      <Count label="In Progress" value={c.in_progress} tone="#895CFF" />
                      <Count label="Completed" value={c.completed} tone="#20D98A" />
                    </dl>
                  ) : (
                    <p className="mt-5 text-sm text-ink-dim">{p.open_jobs} open {p.open_jobs === 1 ? "job" : "jobs"}</p>
                  )}
                  {p.summary && <p className="mt-4 text-[15px]"><b>Focus:</b> <span className="text-ink/90">{p.summary}</span></p>}
                  <div className="mt-auto flex flex-wrap items-center gap-3 pt-4 text-sm">
                    {p.workspace ? (
                      <>
                        <Link to={`/w/${p.key}`} className="text-cyan underline">Open project</Link>
                        <Link to={`/w/${p.key}?tab=analytics`} className="text-cyan underline">Analytics</Link>
                      </>
                    ) : (
                      <Link to={`/tasks?new=1&workspace=${encodeURIComponent(p.key)}`} className="text-cyan underline">New task</Link>
                    )}
                    {p.site && <a className="text-ink-dim underline" href={p.site} target="_blank" rel="noreferrer">{p.site.replace(/^https?:\/\//, "")}</a>}
                    {p.repo && <span className="text-ink-dim">repo {p.repo}</span>}
                    <span className="text-ink-dim">{p.memory_entries} memory {p.memory_entries === 1 ? "entry" : "entries"}</span>
                  </div>
                </article>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

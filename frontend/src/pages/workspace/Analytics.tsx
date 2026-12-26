import { Table } from "../../components/kit";
import { Badge, Card, Empty, Kpi } from "../../components/ui";
import { useResource } from "../../lib/resource";
import type { WorkspaceAnalytics } from "../../lib/workspaceTypes";

const num = (n: number) => n.toLocaleString("en-IN");

/** Real numbers only. A platform that is not connected says so and shows nothing else; a metric
 *  the platform would not give is "not available" with the reason, never 0. */
export function Platforms({ rows }: { rows: WorkspaceAnalytics["platforms"] }) {
  if (!rows.length) return <Empty>No social accounts are registered for this workspace.</Empty>;
  return (
    <Table heads={["Platform", "Account", "State", "Posts published here", "Platform statistics"]}>
      {rows.map((r) => (
        <tr key={`${r.platform}|${r.handle}`} className="align-top">
          <td className="px-2 py-2 capitalize">{r.platform}</td>
          <td className="px-2 py-2">{r.handle}</td>
          <td className="px-2 py-2"><Badge tone={r.connected ? "ok" : "dim"}>{r.connected ? "connected" : "not connected"}</Badge></td>
          <td className="px-2 py-2">{r.connected ? r.published : "-"}</td>
          <td className="px-2 py-2 text-sm">
            {!r.connected && <span className="text-ink-dim">{r.note}</span>}
            {r.connected && !r.stats && <span className="text-ink-dim">No platform numbers yet.</span>}
            {r.stats && (
              <span>
                {Object.entries(r.stats.metrics).map(([k, v]) => `${k.replace(/_/g, " ")} ${num(v)}`).join(" · ")}
                {Object.entries(r.stats.unavailable ?? {}).map(([k, why]) => (
                  <span key={k} className="block text-xs text-warn">{k.replace(/_/g, " ")}: not available ({why})</span>
                ))}
                <span className="block text-xs text-ink-dim">from the latest {r.stats.posts_counted} published posts, as read by the daily run</span>
              </span>
            )}
          </td>
        </tr>
      ))}
    </Table>
  );
}

export function Analytics({ workspaceKey }: { workspaceKey: string }) {
  const { data, error } = useResource<WorkspaceAnalytics>(`/api/workspaces/${encodeURIComponent(workspaceKey)}/analytics`);
  if (error && !data) return <Card accent="#00BFFF" title="Analytics unavailable"><Empty>{error}</Empty></Card>;
  if (!data) return <p className="text-sm text-ink-dim">Loading...</p>;
  const j = data.jobs;
  const c = data.content;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="Jobs" value={j.total} hint={`${j.open} open`} />
        <Kpi label="Completed" value={j.completed} tone="#20D98A" />
        <Kpi label="Failed / cancelled" value={`${j.failed} / ${j.cancelled}`} tone={j.failed ? "#FF5C7A" : "#94A8BA"} />
        <Kpi label="Tokens used by jobs" value={num(j.tokens)} tone="#895CFF" />
      </div>
      <Card accent="#00BFFF" title="Publishing results">
        {data.publishing.assets === 0 ? (
          <Empty>Nothing has been made or published for this workspace.</Empty>
        ) : (
          <p className="text-sm">
            {data.publishing.assets} pieces:{" "}
            {Object.entries(data.publishing.by_status).map(([s, n]) => `${n} ${s}`).join(", ")}.
            {Object.keys(data.publishing.live).length > 0 && (
              <> Live on {Object.entries(data.publishing.live).map(([p, n]) => `${p} (${n})`).join(", ")}.</>
            )}
          </p>
        )}
      </Card>
      {c && (
        <Card accent="#00BFFF" title="Content pipeline (performance entered by hand)">
          {c.readings === 0 ? (
            <Empty>{c.items} items in the pipeline, none measured yet.</Empty>
          ) : (
            <p className="text-sm">
              {c.items} items, {c.published} out. From {c.readings} readings: {num(c.views)} views, {num(c.likes)} likes,{" "}
              {num(c.comments)} comments, {num(c.followers_gained)} followers gained.
            </p>
          )}
        </Card>
      )}
      <Card accent="#00BFFF" title="Connected platforms"><Platforms rows={data.platforms} /></Card>
    </div>
  );
}

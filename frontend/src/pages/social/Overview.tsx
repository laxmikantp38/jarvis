import { Table } from "../../components/kit";
import { Badge, Card, Empty, Kpi } from "../../components/ui";
import { WorkspaceDot } from "../../components/workspace";
import type { OverviewAccount, OverviewSpace } from "../../lib/socialTypes";
import { TestBadge } from "./parts";

function Health({ account }: { account: OverviewAccount }) {
  if (!account.connected) return <Badge tone="dim">not connected</Badge>;
  const h = account.health;
  if (!h) return <span className="text-xs text-ink-dim">not checked yet</span>;
  return (
    <span className="flex flex-col gap-0.5">
      <Badge tone={h.ok ? "ok" : "bad"}>{h.ok ? "healthy" : "needs attention"}</Badge>
      {h.summary && <span className="max-w-sm text-xs text-ink-dim">{h.summary}</span>}
      {!!h.missing?.length && <span className="max-w-sm text-xs text-warn">Missing: {h.missing.join(", ")}</span>}
    </span>
  );
}

function Space({ space }: { space: OverviewSpace }) {
  const c = space.counts;
  return (
    <Card
      accent="#00BFFF"
      title={space.name}
      aside={<span className="flex items-center gap-2"><TestBadge test={space.test} /><WorkspaceDot workspace={space.key} /></span>}
    >
      {space.test && (
        <p className="mb-3 text-xs text-warn">Test mode: every publish runs the whole flow but posts nothing. Results are marked TEST.</p>
      )}
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="Upcoming" value={c.upcoming} tone="#00BFFF" />
        <Kpi label="Waiting for approval" value={c.pending_approval} tone="#FFB547" to="/social?tab=approvals" />
        <Kpi label="Published" value={c.published} tone="#20D98A" />
        <Kpi label="Failed" value={c.failed} tone={c.failed ? "#FF5C7A" : "#94A8BA"} />
      </div>
      {space.accounts.length ? (
        <Table heads={["Platform", "Account", "Health"]}>
          {space.accounts.map((a) => (
            <tr key={`${a.platform}|${a.handle}`} className="align-top">
              <td className="px-2 py-2 capitalize">{a.platform}</td>
              <td className="px-2 py-2">{a.url ? <a className="text-cyan underline" href={a.url} target="_blank" rel="noreferrer">{a.handle}</a> : a.handle}</td>
              <td className="px-2 py-2"><Health account={a} /></td>
            </tr>
          ))}
        </Table>
      ) : (
        <Empty>No social accounts are registered for this workspace.</Empty>
      )}
    </Card>
  );
}

/** Each business workspace: its accounts and their health, test or live, and where its posts stand. */
export function Overview({ spaces }: { spaces: OverviewSpace[] }) {
  if (!spaces.length) return <Card><Empty>No business workspace has a brand yet.</Empty></Card>;
  return <div className="space-y-4">{spaces.map((s) => <Space key={s.key} space={s} />)}</div>;
}

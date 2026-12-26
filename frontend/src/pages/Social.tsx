import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Action } from "../components/Action";
import { Table, stamp } from "../components/kit";
import { Badge, Card, Empty, Kpi } from "../components/ui";
import { PillTabs } from "../components/PillTabs";
import { AccountsTable, Note, PageHead, Unavailable, WorkspaceDot } from "../components/workspace";
import { change } from "../lib/api";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import { changeCue, socialScope } from "../lib/workspaces";
import { useZone } from "../lib/zone";
import type { PostRow, SocialWorkspace } from "../lib/workspaceTypes";
import type { ApprovalCentre as Centre, SocialInsights, SocialOverview } from "../lib/socialTypes";
import { ApprovalCentre } from "./social/ApprovalCentre";
import { Insights } from "./social/Insights";
import { Overview } from "./social/Overview";

const TABS = [
  ["overview", "Overview"],
  ["approvals", "Approval centre"],
  ["posts", "Posts"],
  ["analytics", "Analytics"],
  ["campaigns", "Campaigns"],
  ["videos", "UGC videos"],
  ["captions", "Captions"],
  ["accounts", "Accounts"],
] as const;
type Tab = (typeof TABS)[number][0];
const isTab = (value: string | null): value is Tab => TABS.some(([id]) => id === value);
const APPROVAL_EVENTS = ["approval.requested", "approval.approved", "approval.rejected"];

const STAGE_TONE: Record<string, string> = {
  planned: "dim", created: "cyan", waiting_approval: "warn", published: "ok", failed: "bad", rejected: "dim",
};
const STAGE_LABEL: Record<string, string> = { waiting_approval: "waiting for approval" };

function PostActions({ post, done }: { post: PostRow; done: (message: string) => void }) {
  if (post.blocked) return <span className="block max-w-xs text-xs text-warn">{post.blocked}</span>;
  if (!post.can_publish) return null;
  return (
    <span className="flex flex-wrap gap-1.5">
      <Action
        label="Publish"
        confirm="Publish this post? It goes through the approval and the publish guard."
        run={() => change("POST", `/api/assets/${encodeURIComponent(post.id)}/publish`)}
        done={done}
      />
      <Action label="Reject" confirm="Reject this post? It will not be published." run={() => change("POST", `/api/assets/${encodeURIComponent(post.id)}/reject`)} done={done} />
    </span>
  );
}

function Posts({ spaces, zone, done }: { spaces: SocialWorkspace[]; zone: string; done: (m: string) => void }) {
  const planned = spaces.flatMap((s) => s.planned.map((p) => ({ ...p, space: s })));
  const posts = spaces.flatMap((s) => s.posts.map((p) => ({ ...p, space: s })));
  if (!planned.length && !posts.length) {
    return <Card><Empty>No posts yet. Ask the social media manager to plan a week; planned, created and published posts appear here.</Empty></Card>;
  }
  return (
    <Card accent="#00BFFF" title="Posts">
      <Table heads={["Workspace", "Stage", "Post", "Platforms", "When", ""]}>
        {planned.map((p, i) => (
          <tr key={`${p.plan_id}${i}`} className="align-top">
            <td className="px-2 py-2"><WorkspaceDot workspace={p.space.key} name={p.space.name} /></td>
            <td className="px-2 py-2"><Badge tone="dim">planned</Badge></td>
            <td className="px-2 py-2">{p.angle || `${p.format} post`}</td>
            <td className="px-2 py-2">{p.platforms.join(", ")}</td>
            <td className="px-2 py-2 whitespace-nowrap">{p.day}</td>
            <td className="px-2 py-2" />
          </tr>
        ))}
        {posts.map((p) => (
          <tr key={p.id} className="align-top">
            <td className="px-2 py-2"><WorkspaceDot workspace={p.space.key} name={p.space.name} /></td>
            <td className="px-2 py-2"><Badge tone={STAGE_TONE[p.stage] ?? "dim"}>{STAGE_LABEL[p.stage] ?? p.stage}</Badge></td>
            <td className="px-2 py-2">
              {p.title || p.id}
              {Object.values(p.errors).map((e, i) => <span key={i} className="block max-w-sm text-xs text-bad">{e}</span>)}
            </td>
            <td className="px-2 py-2">{Object.keys(p.published).join(", ") || "-"}</td>
            <td className="px-2 py-2 whitespace-nowrap">{stamp(p.created_at, zone)}</td>
            <td className="px-2 py-2"><PostActions post={p} done={done} /></td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

export function Social() {
  const { project, lastEvent } = useLive();
  const [params, setParams] = useSearchParams();
  const asked = params.get("tab");
  const tab: Tab = isTab(asked) ? asked : "overview";
  const setTab = (id: Tab) => setParams(id === "overview" ? {} : { tab: id }, { replace: true });
  const [note, setNote] = useState("");
  const cue = changeCue(lastEvent, APPROVAL_EVENTS);
  const { data, error, reload } = useResource<{ workspaces: SocialWorkspace[] }>("/api/social", cue, 60_000);
  const overview = useResource<SocialOverview>("/api/social/overview", cue, 60_000);
  const centre = useResource<Centre>(tab === "approvals" ? "/api/social/approvals" : null, cue, 30_000);
  const numbers = useResource<SocialInsights>(tab === "analytics" ? "/api/social/insights" : null, cue);
  const zone = useZone();
  if (error && !data) return <Unavailable what="Business Social Media" error={error} />;
  const spaces = socialScope(data?.workspaces ?? [], project);
  const outsideScope = project !== "all" && !!data && !data.workspaces.some((s) => s.key === project);
  const sum = (pick: (s: SocialWorkspace) => number) => spaces.reduce((n, s) => n + pick(s), 0);
  const keys = new Set(spaces.map((s) => s.key));
  const shown = (overview.data?.workspaces ?? []).filter((s) => keys.has(s.key) && typeof s.counts?.pending_approval === "number");
  const brands = new Set(shown.map((s) => s.brand));
  const waiting = shown.reduce((n, s) => n + s.counts.pending_approval, 0);
  const anyTest = shown.some((s) => s.test);
  const done = (message: string) => { setNote(message); reload(); overview.reload(); centre.reload(); };

  return (
    <>
    <OfficeBackdrop />
    <div className="space-y-4">
      <PageHead
        title="Business Social Media"
        sub="GHUMR, GHUMR Bazaar and Railzy: accounts, campaigns, posts, videos and captions. Publishing needs your approval."
        aside={anyTest ? <Badge tone="warn">TEST MODE</Badge> : undefined}
      />
      {outsideScope && (
        <p role="status" className="glass px-4 py-2 text-sm text-ink-dim">
          The selected project is not a business workspace and never appears here. Showing every business workspace; the personal channel is in Personal Creator Studio.
        </p>
      )}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="Planned" value={sum((s) => s.counts.planned)} tone="#94A8BA" />
        <Kpi label="Created" value={sum((s) => s.counts.created)} tone="#00BFFF" />
        <Kpi label="Waiting for approval" value={overview.data ? waiting : sum((s) => s.counts.waiting_approval)} tone="#FFB547" to="/social?tab=approvals" />
        <Kpi label="Published" value={sum((s) => s.counts.published)} tone="#20D98A" />
      </div>
      <PillTabs tabs={TABS} value={tab} onPick={(id) => { setNote(""); setTab(id); }} label="Business Social Media" />
      <Note text={note} />
      {!data && <p className="text-sm text-ink-dim">Loading...</p>}
      {tab === "overview" && (overview.data ? <Overview spaces={shown} /> : <p className="text-sm text-ink-dim">{overview.error || "Loading..."}</p>)}
      {tab === "approvals" && (centre.data ? (
        <ApprovalCentre
          data={{
            pending: (centre.data.pending ?? []).filter((p) => !p.asset.brand || brands.has(p.asset.brand)),
            history: (centre.data.history ?? []).filter((p) => !p.asset.brand || brands.has(p.asset.brand)),
          }}
          zone={zone}
          done={done}
        />
      ) : <p className="text-sm text-ink-dim">{centre.error || "Loading..."}</p>)}
      {tab === "analytics" && (numbers.data ? (
        <Insights posts={(numbers.data.posts ?? []).filter((p) => !p.asset.brand || brands.has(p.asset.brand))} zone={zone} />
      ) : <p className="text-sm text-ink-dim">{numbers.error || "Loading..."}</p>)}
      {data && tab === "posts" && <Posts spaces={spaces} zone={zone} done={done} />}
      {data && tab === "campaigns" && (
        <Card accent="#00BFFF" title="Campaigns (marketing plans)">
          {spaces.every((s) => s.campaigns.length === 0) ? (
            <Empty>No plan yet. Ask the manager: plan this week for a workspace.</Empty>
          ) : (
            <Table heads={["Workspace", "Plan", "Strategy", "Posts", "Runs"]}>
              {spaces.flatMap((s) => s.campaigns.map((c) => (
                <tr key={c.id} className="align-top">
                  <td className="px-2 py-2"><WorkspaceDot workspace={s.key} name={s.name} /></td>
                  <td className="px-2 py-2">{c.title}</td>
                  <td className="max-w-md px-2 py-2 text-ink-dim">{c.strategy}</td>
                  <td className="px-2 py-2">{c.posts}</td>
                  <td className="px-2 py-2 whitespace-nowrap">{c.first ? `${c.first} to ${c.last}` : "-"}</td>
                </tr>
              )))}
            </Table>
          )}
        </Card>
      )}
      {data && tab === "videos" && (
        <Card accent="#00BFFF" title="UGC and product videos">
          {spaces.every((s) => s.videos.length === 0) ? (
            <Empty>No videos yet. Videos the team makes for the business appear here.</Empty>
          ) : (
            <Table heads={["Workspace", "Video", "Status", "Made", ""]}>
              {spaces.flatMap((s) => s.videos.map((v) => (
                <tr key={v.id} className="align-top">
                  <td className="px-2 py-2"><WorkspaceDot workspace={s.key} name={s.name} /></td>
                  <td className="px-2 py-2">
                    {v.path ? <a className="text-cyan underline" href={`/media/${v.path}`} target="_blank" rel="noreferrer">{v.title || v.id}</a> : v.title || v.id}
                  </td>
                  <td className="px-2 py-2"><Badge tone={STAGE_TONE[v.stage] ?? "dim"}>{STAGE_LABEL[v.stage] ?? v.stage}</Badge></td>
                  <td className="px-2 py-2 whitespace-nowrap">{stamp(v.created_at, zone)}</td>
                  <td className="px-2 py-2"><PostActions post={v} done={done} /></td>
                </tr>
              )))}
            </Table>
          )}
        </Card>
      )}
      {data && tab === "captions" && (
        <Card accent="#00BFFF" title="Captions">
          {spaces.every((s) => s.captions.length === 0) ? (
            <Empty>No captions written yet.</Empty>
          ) : (
            <ul className="space-y-3">
              {spaces.flatMap((s) => s.captions.map((c) => (
                <li key={c.asset_id} className="border-b border-white/5 pb-3 text-sm last:border-0">
                  <p className="flex items-center gap-2"><WorkspaceDot workspace={s.key} name={s.name} /><b>{c.title || c.asset_id}</b><Badge>{c.status}</Badge></p>
                  <p className="mt-1 whitespace-pre-wrap text-ink-dim">{c.caption}</p>
                </li>
              )))}
            </ul>
          )}
        </Card>
      )}
      {data && tab === "accounts" && (
        <div className="space-y-4">
          {spaces.map((s) => (
            <Card key={s.key} title={s.name}>
              <AccountsTable accounts={s.accounts} />
            </Card>
          ))}
        </div>
      )}
    </div>
    </>
  );
}

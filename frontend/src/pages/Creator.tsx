import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { useState } from "react";
import { Table } from "../components/kit";
import { Badge, Card, Empty, Kpi } from "../components/ui";
import { PillTabs } from "../components/PillTabs";
import { AccountsTable, JobsTable, Note, PageHead, Unavailable } from "../components/workspace";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import { changeCue } from "../lib/workspaces";
import { useZone } from "../lib/zone";
import type { Creator as CreatorDoc, CreatorItem } from "../lib/workspaceTypes";
import { Platforms } from "./workspace/Analytics";

const TABS = [
  ["calendar", "Reel calendar"],
  ["pipeline", "Content pipeline"],
  ["tasks", "Vlog ideas & tasks"],
  ["seo", "Titles & SEO"],
  ["thumbnails", "Thumbnails"],
  ["shorts", "Shorts & Reels"],
  ["channels", "Channels"],
] as const;
type Tab = (typeof TABS)[number][0];

const num = (n: number) => n.toLocaleString("en-IN");
const dayLabel = (iso: string) => new Date(`${iso}T00:00`).toLocaleDateString("en-IN", { weekday: "short", day: "2-digit", month: "short" });

function Calendar({ doc }: { doc: CreatorDoc }) {
  const f = doc.footage;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="Footage clips" value={f.clips} tone={f.short ? "#FF5C7A" : "#20D98A"} hint="in the reserve" />
        <Kpi label="Days to fill" value={f.days_to_fill} />
        <Kpi label="Short by" value={f.shortfall} tone={f.short ? "#FFB547" : "#94A8BA"} hint="days without footage" />
        <Kpi label="Ready to ship" value={doc.calendar.ready} tone={doc.calendar.thin ? "#FFB547" : "#20D98A"} hint={doc.calendar.thin ? "thin" : "healthy"} />
      </div>
      <p className="glass px-4 py-2 text-sm text-ink-dim">{f.summary}</p>
      <Card accent="#00BFFF" title="The next seven days">
        <Table heads={["Day", "What", "Stage"]}>
          {doc.calendar.days.map((d) => (
            <tr key={d.on} className="align-top">
              <td className="px-2 py-2 whitespace-nowrap">{dayLabel(d.on)}</td>
              <td className="px-2 py-2">{d.items.length ? d.items.map((i) => i.idea).join("; ") : <span className="text-ink-dim">nothing</span>}</td>
              <td className="px-2 py-2">{d.items.map((i) => i.stage).join("; ") || "-"}</td>
            </tr>
          ))}
        </Table>
      </Card>
      {doc.calendar.gaps.length > 0 && (
        <Card accent="#00BFFF" title={`Days with nothing ready (${doc.calendar.gaps.length})`}>
          <Table heads={["Day", "Why", "What to do"]}>
            {doc.calendar.gaps.map((g) => (
              <tr key={g.on} className="align-top">
                <td className="px-2 py-2 whitespace-nowrap">{dayLabel(g.on)}</td>
                <td className="px-2 py-2">{g.reason}</td>
                <td className="px-2 py-2 text-ink-dim">{g.suggestion}</td>
              </tr>
            ))}
          </Table>
        </Card>
      )}
    </div>
  );
}

function Pipeline({ doc }: { doc: CreatorDoc }) {
  const p = doc.performance;
  return (
    <div className="space-y-4">
      <Card accent="#00BFFF" title="Everything in flight">
        {doc.pipeline.length === 0 ? (
          <Empty>No ideas yet. Capture one in four words, for example: idea dubai airport walkthrough.</Empty>
        ) : (
          <Table heads={["Idea", "Format", "Stage", "Publish on", "Missing copy"]}>
            {doc.pipeline.map((i) => (
              <tr key={i.id} className="align-top">
                <td className="px-2 py-2">{i.idea}</td>
                <td className="px-2 py-2">{i.format}</td>
                <td className="px-2 py-2"><Badge tone="violet">{i.stage}</Badge></td>
                <td className="px-2 py-2 whitespace-nowrap">{i.publish_on ?? "-"}</td>
                <td className="px-2 py-2">{i.missing_copy.join(", ") || "-"}</td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      <Card accent="#00BFFF" title="Performance">
        <p className="mb-3 text-xs text-ink-dim">{p.note}</p>
        {p.readings.length === 0 ? (
          <Empty>Nothing measured yet.</Empty>
        ) : (
          <>
            {p.findings.map((line) => <p key={line} className="mb-2 text-sm">{line}</p>)}
            <Table heads={["Measured", "Platform", "Views", "Likes", "Comments", "Shares", "Followers"]}>
              {p.readings.map((r, i) => (
                <tr key={`${r.item_id}${r.platform}${i}`}>
                  <td className="px-2 py-2">{r.measured_on}</td><td className="px-2 py-2">{r.platform}</td>
                  <td className="px-2 py-2">{num(r.views)}</td><td className="px-2 py-2">{num(r.likes)}</td>
                  <td className="px-2 py-2">{num(r.comments)}</td><td className="px-2 py-2">{num(r.shares)}</td>
                  <td className="px-2 py-2">{num(r.followers_gained)}</td>
                </tr>
              ))}
            </Table>
          </>
        )}
      </Card>
    </div>
  );
}

function Tasks({ doc, zone, done }: { doc: CreatorDoc; zone: string; done: (m: string) => void }) {
  return (
    <div className="space-y-4">
      <Card accent="#00BFFF" title="Vlog ideas">
        {doc.ideas.length === 0 ? (
          <Empty>No ideas waiting. New ideas captured from the command bar show up here.</Empty>
        ) : (
          <ul className="space-y-2 text-sm">
            {doc.ideas.map((i) => (
              <li key={i.id}><b>{i.idea}</b> <Badge>{i.stage}</Badge>{i.concept && <span className="block text-ink-dim">{i.concept}</span>}</li>
            ))}
          </ul>
        )}
      </Card>
      <Card accent="#00BFFF" title="Tasks for the creator"><JobsTable jobs={doc.tasks} zone={zone} done={done} /></Card>
    </div>
  );
}

function Seo({ doc }: { doc: CreatorDoc }) {
  return (
    <Card accent="#00BFFF" title="Titles, descriptions and tags, per platform">
      {doc.seo.length === 0 ? (
        <Empty>No copy written yet. Titles, descriptions and tags appear once an idea has copy.</Empty>
      ) : (
        <ul className="space-y-4">
          {doc.seo.map((c) => (
            <li key={`${c.item_id}${c.platform}`} className="border-b border-white/5 pb-3 text-sm last:border-0">
              <p className="text-xs text-ink-dim">{c.idea} · {c.platform}</p>
              <p className="mt-1 font-semibold">{c.title || "No title yet"}</p>
              {c.hook && <p className="text-ink-dim">Hook: {c.hook}</p>}
              {c.description && <p className="mt-1 whitespace-pre-wrap">{c.description}</p>}
              {c.tags.length > 0 && <p className="mt-1 text-cyan">{c.tags.map((t) => `#${t.replace(/^#/, "")}`).join(" ")}</p>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Shorts({ items }: { items: CreatorItem[] }) {
  return (
    <Card accent="#00BFFF" title="Shorts and Reels">
      {items.length === 0 ? (
        <Empty>No Shorts or Reels planned. Items aimed at YouTube or Instagram appear here.</Empty>
      ) : (
        <Table heads={["Idea", "Platforms", "Stage", "Publish on"]}>
          {items.map((i) => (
            <tr key={i.id}>
              <td className="px-2 py-2">{i.idea}</td><td className="px-2 py-2">{i.platforms.join(", ")}</td>
              <td className="px-2 py-2">{i.stage}</td><td className="px-2 py-2">{i.publish_on ?? "-"}</td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}

export function Creator() {
  const { lastEvent } = useLive();
  const [tab, setTab] = useState<Tab>("calendar");
  const [note, setNote] = useState("");
  const { data, error, reload } = useResource<CreatorDoc>("/api/creator", changeCue(lastEvent), 60_000);
  if (error && !data) return <Unavailable what="Personal Creator Studio" error={error} />;
  const zone = useZone();
  const done = (m: string) => { setNote(m); reload(); };
  return (
    <>
    <OfficeBackdrop />
    <div className="space-y-4">
      <PageHead
        title="Personal Creator Studio"
        sub={`${data?.workspace.name ?? "Explore The Unmapped"}: reels, footage, vlog ideas and channel numbers. Only this personal channel appears here.`}
      />
      <PillTabs tabs={TABS} value={tab} onPick={(id) => { setNote(""); setTab(id); }} label="Personal Creator Studio" />
      <Note text={note} />
      {!data && <p className="text-sm text-ink-dim">Loading...</p>}
      {data && tab === "calendar" && <Calendar doc={data} />}
      {data && tab === "pipeline" && <Pipeline doc={data} />}
      {data && tab === "tasks" && <Tasks doc={data} zone={zone} done={done} />}
      {data && tab === "seo" && <Seo doc={data} />}
      {data && tab === "thumbnails" && (
        <Card accent="#00BFFF" title="Thumbnail ideas">
          {data.thumbnails.length === 0 ? <Empty>No thumbnail ideas yet.</Empty> : (
            <ul className="space-y-2 text-sm">
              {data.thumbnails.map((t) => <li key={t.item_id}><b>{t.idea}</b><span className="block text-ink-dim">{t.thumbnail_idea}</span></li>)}
            </ul>
          )}
        </Card>
      )}
      {data && tab === "shorts" && <Shorts items={data.shorts} />}
      {data && tab === "channels" && (
        <div className="space-y-4">
          <Card accent="#00BFFF" title="Accounts"><AccountsTable accounts={data.accounts} /></Card>
          <Card accent="#00BFFF" title="Channel analytics"><Platforms rows={data.channels} /></Card>
        </div>
      )}
    </div>
    </>
  );
}

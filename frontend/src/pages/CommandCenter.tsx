import { isRoutine } from "../lib/workspaces";
import { Link } from "react-router-dom";
import { Badge, Card, CountBadge, Empty } from "../components/ui";
import { ago } from "../components/kit";
import { feedOf } from "../lib/filter";
import { asReport, systemHealth } from "../lib/health";
import { useNow } from "../lib/clock";
import { CommandSkeleton } from "./command/skeleton";
import { useEffect, useState } from "react";
import { useLive } from "../lib/live";
import { reportUrl } from "../lib/reports";
import type { ReportDoc } from "../lib/reports";
import { useResource } from "../lib/resource";
import { useSpaces } from "../lib/spaces";
import type { CalendarDoc } from "../lib/workspaceTypes";
import { Count } from "../components/fx/Count";
import { BackdropFx } from "../components/fx/BackdropFx";
import { Sweep } from "../components/fx/Sweep";
import { ICON, CreatorRow, HealthTile, Hero, NotConnected, OpsRow, Panel, Tile } from "./command/parts";
import { Highlights, Performance, Quick, Recent, Team, Upcoming } from "./command/panels";
import type { PendingApproval, Overview } from "../lib/types";
import { ProviderHealth } from "../components/ProviderHealth";
import { QueueCard } from "../components/QueueCard";

/** Events after which a model was called; provider health refreshes on these, or each minute. */
const MODEL_EVENTS = new Set(["agent.completed", "task.completed", "task.failed"]);

function Approvals({ waiting }: { waiting: number }) {
  const cue = useLive().overview?.last_event_id ?? 0;
  const { data } = useResource<{ pending?: PendingApproval[] }>("/api/approvals", cue);
  const pending = data?.pending ?? [];
  return (
    <Card
      tone={waiting ? "violet" : undefined}
      className="!p-4"
      title={
        <Link to="/approvals" title="Waiting on you" className="flex items-center gap-2 hover:text-cyan">
          Pending approvals <CountBadge n={waiting} />
        </Link>
      }
    >
      {pending.length === 0 ? (
        <Empty>Nothing pending. Anything that needs your OK lands here.</Empty>
      ) : (
        <ul className="divide-y divide-white/5">
          {pending.slice(0, 4).map((a) => (
            <li key={a.id} className="flex items-center gap-3 py-2 text-sm">
              <span aria-hidden className="grid h-5 w-5 shrink-0 place-items-center rounded-md bg-violet/30 text-[11px] text-violet">&#9679;</span>
              <span className="min-w-0 flex-1 truncate">{a.job?.title || a.action}</span>
              <Badge tone="warn">{a.left_minutes}m left</Badge>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function SideCards({ data }: { data: Overview }) {
  const { usage } = data;
  return (
    <>
      <Card title="AI usage today · all projects">
        {usage.calls === 0 ? (
          <Empty>No model calls today.</Empty>
        ) : (
          <dl className="grid grid-cols-3 gap-2 text-center">
            <div><dd className="font-display text-xl font-bold">{usage.calls}</dd><dt className="text-[11px] text-ink-dim">Calls</dt></div>
            <div><dd className="font-display text-xl font-bold">{usage.tokens.toLocaleString("en-IN")}</dd><dt className="text-[11px] text-ink-dim">Tokens</dt></div>
            <div><dd className="font-display text-xl font-bold">${usage.cost_usd.toFixed(2)}</dd><dt className="text-[11px] text-ink-dim">Cost</dt></div>
          </dl>
        )}
      </Card>
      <Card title="Upcoming">
        {data.triggers.length === 0 ? (
          <Empty>Nothing is scheduled.</Empty>
        ) : (
          <ul className="space-y-2">
            {data.triggers.map((t) => (
              <li key={t.key} className="flex justify-between gap-2 text-xs">
                <span className="truncate">{t.title}</span>
                <span className="shrink-0 text-ink-dim">{t.next}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}


/** The date as YYYY-MM-DD in the owner's zone, `plus` days from the moment given. */
function dayIn(zone: string, ms: number, plus = 0): string {
  return new Date(ms + plus * 86_400_000).toLocaleDateString("en-CA", { timeZone: zone });
}

/** The office scene behind the dashboard, as in the design: dimmed so the cards stay readable. */
function OfficeBackdrop() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10">
      <img src="/assets/studio/backgrounds/office.webp" alt="" className="h-full w-full object-cover opacity-70" />
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_50%_35%,rgba(5,14,28,0.25)_0%,rgba(5,14,28,0.62)_60%,rgba(5,14,28,0.85)_100%)]" />
      <BackdropFx />
      <Sweep />
    </div>
  );
}

/** `under`: the cards alone, below the office, which already has the assistant and the background. */
export function CommandCenter({ under = false }: { under?: boolean }) {
  const { overview, error, checks, connected, project, setProject, lastEvent } = useLive();
  const cue = overview?.last_event_id ?? 0;
  const modelCue = lastEvent && MODEL_EVENTS.has(lastEvent.type) ? lastEvent.id : null;
  const now = useNow(overview?.now);
  const spaces = useSpaces(overview, cue);
  const team = useResource<{ members?: { key: string; photo: string }[] }>("/api/team", cue, 60_000);
  const report = useResource<ReportDoc>(reportUrl(30, project), cue, 60_000);
  const service = useResource<unknown>("/api/health", cue, 30_000);
  // When the overview last arrived, for the "Updated Xs ago" on the live tiles.
  const [overviewAt, setOverviewAt] = useState<number | null>(null);
  useEffect(() => {
    if (overview) setOverviewAt(Date.now());
  }, [overview]);
  const zone = overview?.zone ?? "UTC";
  const today = dayIn(zone, now);
  const tomorrow = dayIn(zone, now, 1);
  const calendar = useResource<CalendarDoc>(`/api/calendar?from=${today}&to=${dayIn(zone, now, 2)}&workspace=all`, cue, 120_000);
  if (!overview) {
    return error ? (
      <Card title="Could not load"><p role="alert" className="text-sm text-bad">{error}. Trying again shortly.</p></Card>
    ) : (
      <CommandSkeleton />
    );
  }
  const data = overview;
  const health = systemHealth({ online: data.online, connected, error, checks });
  const checkOf = new Map(checks.map((c) => [c.key, c]));
  const photos = new Map((team.data?.members ?? []).filter((m) => m.photo).map((m) => [m.key, m.photo]));
  const names = new Map(data.team.map((m) => [m.key, m.name]));
  const employees = data.team.filter((m) => m.key !== "chief");
  const k = data.kpis;
  const business = spaces.filter((s) => s.division !== "personal");
  const creator = spaces.filter((s) => s.division === "personal");
  // Daily routines (wake, gym) belong to Alarms; the schedule shows real plans, as the calendar does by default.
  const items = (calendar.data?.items ?? []).filter((item) => !isRoutine(item));
  const completed = report.data?.kpis?.tasks_completed ?? null;
  return (
    <>
    {!under && <OfficeBackdrop />}
    <div className="space-y-[17px]">
      {error && <p role="alert" className="rounded-xl bg-warn/15 px-3 py-2 text-sm text-warn">Showing the last data; {error}.</p>}
      <div className={`grid items-start pb-[7px] ${under ? "gap-[26px] xl:grid-cols-2" : "xl:grid-cols-[458fr_385fr_522fr]"}`}>
        <div className="min-w-0 space-y-[23px]">
          <div className="grid grid-cols-5 gap-[9px]">
            <Tile icon={ICON.layers} tone="#00BFFF" value={<Count value={spaces.length} />} label="Workspaces" to="/workspaces" />
            <Tile icon={ICON.check} tone="#20D98A" value={<Count value={k.active} />} label="Active Tasks" to="/tasks" />
            <Tile icon={ICON.progress} tone="#895CFF" value={<Count value={k.in_progress} />} label="In Progress" to="/tasks" />
            <Tile icon={ICON.check} tone="#20D98A" value={completed === null ? "—" : <Count value={completed} />} loading={completed === null && report.loading} label="Completed" hint="(30 days)" to="/reports" />
            <Tile icon={ICON.clock} tone="#FF4D7A" value={<Count value={k.approvals} />} label="Pending Approval" to="/approvals" />
          </div>
          <Panel icon={ICON.briefcase} title="Business Operations" sub="Websites, Products, Marketing & Growth" className={`${under ? "" : "ml-[23px] mr-[49px]"} h-[227px]`}>
            {business.length === 0 ? <Empty action={{ label: "Add a workspace", to: "/workspaces" }}>No business workspaces yet.</Empty> : (
              <div className="min-h-0 flex-1 space-y-2 overflow-hidden">
                {business.map((s) => <OpsRow key={s.key} s={s} check={checkOf.get(s.key)} />)}
              </div>
            )}
          </Panel>
        </div>
        {!under && <Hero data={data} />}
        <div className="min-w-0 space-y-[23px]">
          <div className="grid grid-cols-5 gap-[11px]">
            <Tile icon={ICON.people} tone="#00BFFF" value={<Count value={employees.length} />} label="AI Employees" hint={data.online ? "Online" : "Offline"} to="/team" />
            <HealthTile percent={health.percent} machine={data.machine} report={asReport(service.data)} />
            <Tile icon={ICON.chip} tone="#895CFF" value={<Count value={data.usage.cost_usd} format={(n) => `$${n.toFixed(2)}`} />} label="AI Usage (Today)" to="/ai" />
            <NotConnected icon={ICON.bolt} tone="#FFB547" label="Content Reach" />
            <NotConnected icon={ICON.play} tone="#FF4D5E" label="YT Subscribers" />
          </div>
          <Panel icon={ICON.camera} title="Creator Operations" sub="Vlogging, Travel & Lifestyle" className={`${under ? "" : "ml-[51px] mr-[55px]"} h-[227px]`}>
            {creator.length === 0 ? <Empty action={{ label: "Add a workspace", to: "/workspaces" }}>No creator workspace yet.</Empty> : (
              <div className="scroll min-h-0 flex-1 space-y-2 overflow-y-auto">
                {creator.map((s) => <CreatorRow key={s.key} s={s} check={checkOf.get(s.key)} />)}
              </div>
            )}
          </Panel>
        </div>
      </div>
      <div className="grid gap-[14px] xl:grid-cols-[510fr_495fr_332fr]">
        <Performance report={report.data} spaces={spaces} project={project} setProject={setProject} updatedAt={report.updatedAt} />
        <Team data={data} photos={photos} />
        <Highlights today={today} items={items} videos={report.data?.kpis?.videos_made ?? null} checks={checks} spaces={spaces} approvals={k.approvals} />
      </div>
      <div className="grid gap-[15px] xl:grid-cols-[440fr_458fr_437fr]">
        <Recent events={feedOf(data.events, project, 4)} names={names} updatedAt={overviewAt} />
        <Upcoming items={items} today={today} tomorrow={tomorrow} zone={zone} now={now} loading={calendar.loading && !calendar.data} updatedAt={calendar.updatedAt} />
        <Quick name={data.name} />
      </div>
      <div className="grid gap-[15px] xl:grid-cols-2">
        <ProviderHealth cue={modelCue} zone={zone} />
        <QueueCard cue={cue} zone={zone} />
      </div>
      <Approvals waiting={k.approvals} />
      <div className="grid gap-5 lg:grid-cols-2 2xl:grid-cols-3">
        <Card title="Recently completed">
          {data.completed.length === 0 ? (
            <Empty>Nothing completed yet.</Empty>
          ) : (
            <ul className="space-y-2">
              {data.completed.map((j) => (
                <li key={j.id} className="text-xs">
                  <p className="truncate font-medium">{j.title}</p>
                  <p className="text-ink-dim">{j.member_name}{j.finished_at ? ` · ${ago(j.finished_at)}` : ""}</p>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <SideCards data={data} />
      </div>
    </div>
    </>
  );
}

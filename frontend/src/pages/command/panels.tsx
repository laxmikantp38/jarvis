import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { AnimPath, Count } from "../../components/fx/Count";
import { Person } from "../../components/Person";
import { Fresh, Skeleton } from "../../components/Skeleton";
import { Empty, StatusChip, describe } from "../../components/ui";
import { ago } from "../../components/kit";
import { ALL } from "../../lib/live";
import { artOf, poseOf } from "../../lib/office";
import { MemberModal } from "../office/MemberModal";
import type { SiteCheck } from "../../lib/live";
import type { ReportDoc } from "../../lib/reports";
import type { Space } from "../../lib/spaces";
import type { Overview, LiveEvent } from "../../lib/types";
import type { CalendarItem } from "../../lib/workspaceTypes";
import { colourOf } from "../../lib/workspaces";
import { ICON, Panel, Svg } from "./parts";

/** "Bazaar", "Vlogging": the short names the performance tabs use. */
function tabName(s: Space): string {
  if (s.division === "personal") return "Vlogging";
  return s.name.replace(/^GHUMR\s+/, "");
}

/** Width and height of an element, kept current, so the chart is drawn at its real size. */
function useSize(): [React.RefObject<HTMLDivElement>, { w: number; h: number }] {
  const ref = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 360, h: 120 });
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const read = () => setSize({ w: Math.max(160, el.clientWidth), h: Math.max(70, el.clientHeight) });
    read();
    if (typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(read);
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  return [ref, size];
}

/** A smooth line through the points (Catmull-Rom turned into cubic curves). */
function smooth(points: [number, number][]): string {
  if (points.length < 2) return points.length ? `M${points[0][0]} ${points[0][1]}` : "";
  let d = `M${points[0][0].toFixed(1)} ${points[0][1].toFixed(1)}`;
  for (let i = 0; i < points.length - 1; i++) {
    const p0 = points[i - 1] ?? points[i], p1 = points[i], p2 = points[i + 1], p3 = points[i + 2] ?? p2;
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
    const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
    d += ` C${c1[0].toFixed(1)} ${c1[1].toFixed(1)} ${c2[0].toFixed(1)} ${c2[1].toFixed(1)} ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
  }
  return d;
}

/** Performance Overview: tasks completed and failed per day, with tabs that pick the page's workspace. */
export function Performance({ report, spaces, project, setProject, updatedAt = null }: {
  report: ReportDoc | null; spaces: Space[]; project: string; setProject: (key: string) => void; updatedAt?: number | null;
}) {
  const [box, { w: W, h: H }] = useSize();
  const trend = report?.trend ?? [];
  const L = 34, B = 20, T = 8, R = 8;
  const max = Math.max(1, ...trend.map((p) => Math.max(p.completed, p.failed)));
  const top = max <= 4 ? 4 : Math.ceil(max / 4) * 4;
  const x = (i: number) => L + (trend.length > 1 ? (i / (trend.length - 1)) * (W - L - R) : 0);
  const y = (v: number) => T + (1 - v / top) * (H - T - B);
  const pts = (pick: (p: (typeof trend)[number]) => number): [number, number][] => trend.map((p, i) => [x(i), y(pick(p))]);
  const done = pts((p) => p.completed), failed = pts((p) => p.failed);
  const areaOf = (line: [number, number][]) => (line.length > 1 ? `${smooth(line)} L${x(trend.length - 1).toFixed(1)} ${H - B} L${L} ${H - B}Z` : "");
  const ticks = [0, 1, 2, 3, 4].map((i) => (top / 4) * i);
  const dayLabel = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-US", { month: "short", day: "2-digit" });
  const labelAt = trend.length > 1 ? [0, 0.2, 0.4, 0.6, 0.8, 1].map((f) => Math.round(f * (trend.length - 1))) : [];
  const k = report?.kpis;
  return (
    <Panel icon={ICON.bars} title={<>Performance Overview <span className="text-sm font-normal text-ink-dim">(Last 30 Days)</span></>} aside={<Fresh at={updatedAt} />} className="h-[199px]">
      <div role="group" aria-label="Performance workspace" className="mb-2 flex w-fit flex-wrap gap-0.5 rounded-full border border-cyan/40 bg-[#0a1b2e] p-0.5 text-xs">
        {[{ key: ALL, label: "All" }, ...spaces.map((s) => ({ key: s.key, label: tabName(s) }))].map((t) => (
          <button
            key={t.key}
            type="button"
            aria-pressed={project === t.key}
            onClick={() => setProject(t.key)}
            className={`rounded-full px-3.5 py-0.5 font-medium ${project === t.key ? "bg-cyan text-[#04111f] shadow-[0_0_10px_rgba(0,191,255,0.6)]" : "text-ink/85 hover:bg-white/10"}`}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div className="flex min-h-0 flex-1 items-stretch gap-3">
        <div ref={box} className="min-h-0 min-w-0 flex-1">
          <svg width={W} height={H} className="block" role="img" aria-label="Tasks completed and failed per day">
            <defs>
              <linearGradient id="perfArea" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#00BFFF" stopOpacity=".55" /><stop offset="1" stopColor="#00BFFF" stopOpacity="0" /></linearGradient>
              <linearGradient id="perfFail" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#895CFF" stopOpacity=".5" /><stop offset="1" stopColor="#895CFF" stopOpacity="0" /></linearGradient>
            </defs>
            {ticks.map((t) => (
              <g key={t}>
                <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke="#fff" strokeOpacity=".08" />
                <text x={L - 6} y={y(t) + 3} textAnchor="end" fontSize="11" fill="#94A8BA">{t}</text>
              </g>
            ))}
            {trend.length > 1 && <AnimPath d={areaOf(failed)} fill="url(#perfFail)" />}
            {trend.length > 1 && <AnimPath d={areaOf(done)} fill="url(#perfArea)" />}
            {trend.length > 1 && <AnimPath d={smooth(failed)} fill="none" stroke="#895CFF" strokeWidth="2.2" />}
            {trend.length > 1 && <AnimPath d={smooth(done)} fill="none" stroke="#00BFFF" strokeWidth="2.4" style={{ filter: "drop-shadow(0 0 4px #00BFFF)" }} />}
            {labelAt.map((i) => <text key={i} x={Math.min(Math.max(x(i), L + 12), W - 26)} y={H - 4} textAnchor="middle" fontSize="11" fill="#94A8BA">{dayLabel(trend[i].day)}</text>)}
            {report === null && <foreignObject x={L} y={T} width={Math.max(0, W - L - R)} height={Math.max(0, H - T - B)}><Skeleton className="h-full w-full" /></foreignObject>}
            {report !== null && trend.length < 2 && <text x={W / 2} y={H / 2} textAnchor="middle" fontSize="12" fill="#94A8BA">No task data yet</text>}
          </svg>
        </div>
        <ul className="w-[8.5rem] shrink-0 space-y-1 text-xs">
          <li className="flex items-center justify-between gap-2"><span><span className="mr-1.5 inline-block h-2 w-2 rounded-full bg-cyan" />Completed</span><b className="text-sm">{k ? <Count value={k.tasks_completed} /> : <Skeleton className="inline-block h-3.5 w-7 align-middle" />}</b></li>
          <li className="flex items-center justify-between gap-2"><span><span className="mr-1.5 inline-block h-2 w-2 rounded-full bg-violet" />Failed</span><b className="text-sm">{k ? <Count value={k.tasks_failed} /> : <Skeleton className="inline-block h-3.5 w-7 align-middle" />}</b></li>
          <li className="flex items-center justify-between gap-2"><span><span className="mr-1.5 inline-block h-2 w-2 rounded-full bg-ok" />Videos made</span><b className="text-sm">{k ? <Count value={k.videos_made} /> : <Skeleton className="inline-block h-3.5 w-7 align-middle" />}</b></li>
          <li className="pt-1 text-[10px] leading-tight text-ink-dim">Traffic, reach, views: not connected</li>
        </ul>
      </div>
    </Panel>
  );
}

const ROLE_ICON: Record<string, string> = { assistant: ICON.clock, engineer: ICON.code, qa: ICON.shield, manager: ICON.mega, producer: ICON.camera, growth: ICON.bars };
const FRAME: Record<string, string> = { assistant: "#FF8FC8", engineer: "#3B8CFF", qa: "#20D9C0", manager: "#D44FD0", producer: "#FFB547", growth: "#35D0C0" };
const STATE_TONE: Record<string, "ok" | "warn" | "bad" | "cyan"> = { working: "cyan", idle: "ok", thinking: "cyan", reviewing: "cyan", "waiting on you": "warn", blocked: "bad", paused: "warn", error: "bad" };

/** A role's portrait cropped from the design; a cast photo wins, and initials stand in if the image is missing. */
function Portrait({ m, photo }: { m: Overview["team"][number]; photo?: string }) {
  const [broken, setBroken] = useState(false);
  const src = photo || artOf("team", m.key);
  if (!src || (broken && !photo)) return <Person name={m.name} initials={m.initials} colour={m.colour} size="xl" />;
  return (
    <img
      src={src}
      alt={m.name}
      onError={() => setBroken(true)}
      className="aspect-[105/78] w-full rounded-lg object-cover"
    />
  );
}

/** AI Team: the employees (not the assistant itself), with role icon, title and a real status chip. */
export function Team({ data, photos }: { data: Overview; photos: Map<string, string> }) {
  const staff = data.team.filter((m) => m.key !== "chief");
  const [opened, setOpened] = useState("");
  const shown = staff.find((m) => m.key === opened);
  return (
    <Panel icon={ICON.people} title={<>AI Team <span className="text-sm font-normal text-ink-dim">– Your Virtual Employees</span></>} aside={<Link to="/team" aria-label="Open the team" className="text-ink-dim hover:text-ink"><Svg d={ICON.chevron} size={18} /></Link>} className="h-[199px]">
      {staff.length === 0 ? (
        <Empty action={{ label: "Open the team", to: "/team" }}>The team is not running.</Empty>
      ) : (
        <div className="grid min-h-0 flex-1 gap-1.5" style={{ gridTemplateColumns: `repeat(${staff.length}, minmax(0, 1fr))` }}>
          {staff.map((m) => (
            <button type="button" key={m.key} onClick={() => setOpened(m.key)} aria-label={`${m.name}, ${m.title}`} className="lift flex min-w-0 flex-col items-center justify-between rounded-xl border-2 p-[3px] text-center" style={{ borderColor: FRAME[m.key] ?? "#00BFFF", background: `linear-gradient(180deg, ${FRAME[m.key] ?? "#00BFFF"}22, #0a1b2e)`, boxShadow: `0 0 14px ${FRAME[m.key] ?? "#00BFFF"}55` }}>
              <Portrait m={m} photo={photos.get(m.key)} />
              <p className="mt-1 flex w-full items-center justify-center gap-1 text-[11px] font-semibold leading-tight">
                <Svg d={ROLE_ICON[m.key] ?? ICON.people} size={13} className="text-cyan" />
                <span className="line-clamp-2" title={m.title}>{m.title}</span>
              </p>
              <StatusChip tone={STATE_TONE[m.state] ?? "ok"}>{m.state === "waiting on you" ? "Waiting" : m.state[0].toUpperCase() + m.state.slice(1)}</StatusChip>
            </button>
          ))}
        </div>
      )}
      {shown && <MemberModal member={{ ...shown, photo: photos.get(shown.key) ?? "", pose: poseOf({ state: shown.state }) }} onClose={() => setOpened("")} />}
    </Panel>
  );
}

function Row({ ok, to, children }: { ok: boolean; to: string; children: React.ReactNode }) {
  return (
    <li>
      <Link to={to} className="flex items-center gap-2.5 rounded-lg py-[3px] text-[12px] hover:bg-white/5">
        <span className={`grid h-5 w-5 shrink-0 place-items-center rounded-full text-[11px] font-bold ${ok ? "bg-ok text-[#04111f]" : "border-2 border-ink-dim"}`}>{ok ? "✓" : ""}</span>
        <span className="min-w-0 flex-1 truncate" title={typeof children === "string" ? children : undefined}>{children}</span>
        <Svg d={ICON.chevron} size={15} className="text-ink-dim" />
      </Link>
    </li>
  );
}

/** Today's Highlights: a checklist made from real posts, videos, site checks and approvals. */
export function Highlights({ today, items, videos, checks, spaces, approvals }: {
  today: string; items: CalendarItem[]; videos: number | null; checks: SiteCheck[]; spaces: Space[]; approvals: number;
}) {
  const posts = items.filter((i) => i.kind === "post" && i.day === today);
  const names = [...new Set(posts.map((p) => p.workspace_name).filter(Boolean))];
  const nameOf = new Map(spaces.map((s) => [s.key, s.name]));
  return (
    <Panel icon={ICON.check} title="Today's Highlights" className="h-[199px]">
      <ul className="scroll min-h-0 flex-1 divide-y divide-white/5 overflow-y-auto">
        <Row ok={posts.length > 0} to="/calendar">{posts.length} post{posts.length === 1 ? "" : "s"} scheduled{names.length ? ` (${names.join(", ")})` : ""}</Row>
        {videos !== null && <Row ok={videos > 0} to="/content">{videos} video{videos === 1 ? "" : "s"} generated (30 days)</Row>}
        {checks.map((c) => <Row key={c.key} ok={c.ok} to={`/w/${c.key}`}>{nameOf.get(c.key) ?? c.key} website health: {c.ok ? "OK" : `down (${c.status || "no answer"})`}</Row>)}
        <Row ok={approvals === 0} to="/approvals">{approvals === 0 ? "Nothing awaiting your approval" : `${approvals} item${approvals === 1 ? "" : "s"} awaiting your approval`}</Row>
      </ul>
    </Panel>
  );
}

function eventIcon(type: string): { d: string; tone: string } {
  if (type.includes("failed")) return { d: ICON.shield, tone: "#FF4D5E" };
  if (type.includes("completed")) return { d: ICON.check, tone: "#20D98A" };
  if (type.includes("approval")) return { d: ICON.bell, tone: "#895CFF" };
  if (type.includes("video") || type.includes("render")) return { d: ICON.play, tone: "#FF4D5E" };
  return { d: ICON.code, tone: "#00BFFF" };
}

/** Recent Activity (Live): the newest events, with an icon by type and the time ago. */
export function Recent({ events, names, updatedAt = null }: { events: LiveEvent[]; names: Map<string, string>; updatedAt?: number | null }) {
  const ask = () => (document.querySelector('input[aria-label="Command"]') as HTMLInputElement | null)?.focus();
  return (
    <Panel icon={ICON.bars} title={<>Recent Activity <span className="text-sm font-normal text-ink-dim">(Live)</span></>} aside={<Fresh at={updatedAt} />} className="h-[178px]">
      {events.length === 0 ? (
        <Empty action={{ label: "Ask the team", onClick: ask }}>Nothing has happened yet. Work started from the command bar shows up here.</Empty>
      ) : (
        <ul className="min-h-0 flex-1 space-y-1.5 overflow-hidden">
          {events.map((e) => {
            const ic = eventIcon(e.type);
            return (
              <li key={e.id} className="flex items-center gap-2.5 text-[13px]">
                <span style={{ color: ic.tone }}><Svg d={ic.d} size={17} /></span>
                <span className="min-w-0 flex-1 truncate" title={`${e.member ? `${names.get(e.member) ?? e.member} – ` : ""}${describe(e.type, e.data)}`}>{e.member ? `${names.get(e.member) ?? e.member} – ` : ""}{describe(e.type, e.data)}</span>
                <span className="shrink-0 text-xs text-ink-dim">{ago(e.at)}</span>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}

/** Upcoming Schedule: today and tomorrow from the calendar, with a dot in the workspace's colour. */
export function Upcoming({ items, today, tomorrow, zone, now, loading = false, updatedAt = null }: { items: CalendarItem[]; today: string; tomorrow: string; zone: string; now: number; loading?: boolean; updatedAt?: number | null }) {
  const rows = items
    .filter((i) => (i.day === today || i.day === tomorrow) && (!i.at || Date.parse(i.at) >= now))
    .sort((a, b) => (a.day + (a.at ?? "")).localeCompare(b.day + (b.at ?? "")))
    .slice(0, 4);
  return (
    <Panel icon={ICON.clock} title="Upcoming Schedule" aside={<><Fresh at={updatedAt} /><Link to="/calendar" className="text-xs font-semibold text-cyan hover:underline">View Calendar →</Link></>} className="h-[178px]">
      {loading ? (
        <div className="space-y-2 pt-1" aria-busy="true">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-4 w-full" />)}</div>
      ) : rows.length === 0 ? (
        <Empty action={{ label: "Plan something", to: "/calendar" }}>Nothing is scheduled for today or tomorrow.</Empty>
      ) : (
        <ul className="min-h-0 flex-1 space-y-1.5 overflow-hidden">
          {rows.map((i) => (
            <li key={i.id} className="flex items-center gap-3 text-[13px]">
              <span className="w-16 shrink-0 font-medium">{i.day === today ? "Today" : "Tomorrow"}</span>
              <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: colourOf(i.workspace) }} />
              <span className="w-[4.5rem] shrink-0 text-ink-dim">{i.at ? new Date(i.at).toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", hour12: true, timeZone: zone }) : "All day"}</span>
              <span className="min-w-0 flex-1 truncate" title={i.title}>{i.title}</span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

/** Quick Actions: eight coloured tiles, each to the real page or form. */
export function Quick({ name }: { name: string }) {
  const tiles: { label: string; icon: string; tone: string; to?: string }[] = [
    { label: "Create Task", icon: ICON.plus, tone: "#3B8CFF", to: "/tasks?new=1" },
    { label: "Generate Video", icon: ICON.play, tone: "#895CFF", to: "/content" },
    { label: "Create Campaign", icon: ICON.mega, tone: "#E24FA8", to: "/social" },
    { label: "Website Check", icon: ICON.globe, tone: "#20D9C0", to: "/workspaces" },
    { label: "Plan Vlog", icon: ICON.camera, tone: "#FFB547", to: "/creator" },
    { label: "View Reports", icon: ICON.bars, tone: "#3B8CFF", to: "/reports" },
    { label: "Set Reminder", icon: ICON.bell, tone: "#FFB547", to: "/alarms" },
    { label: `Ask ${name}`, icon: ICON.sparkle, tone: "#895CFF" },
  ];
  const ask = () => (document.querySelector('input[aria-label="Command"]') as HTMLInputElement | null)?.focus();
  return (
    <Panel icon={ICON.bolt} title="Quick Actions" className="h-[178px]">
      <div className="grid min-h-0 flex-1 grid-cols-4 gap-2">
        {tiles.map((t) => {
          const inner = (
            <>
              <span style={{ color: t.tone, filter: `drop-shadow(0 0 5px ${t.tone})` }}><Svg d={t.icon} size={24} /></span>
              <span className="mt-1 text-[11px] font-medium leading-tight">{t.label}</span>
            </>
          );
          const cls = "lift flex flex-col items-center justify-center rounded-xl border px-1 text-center";
          const style = { borderColor: t.tone, background: `linear-gradient(165deg, ${t.tone}55, ${t.tone}1a)` };
          return t.to ? (
            <Link key={t.label} to={t.to} className={cls} style={style}>{inner}</Link>
          ) : (
            <button key={t.label} type="button" onClick={ask} className={cls} style={style}>{inner}</button>
          );
        })}
      </div>
    </Panel>
  );
}


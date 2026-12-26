import { Fragment, useState } from "react";
import { Link } from "react-router-dom";
import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { Card, Empty } from "../components/ui";
import { Unavailable } from "../components/workspace";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import { KIND_LABEL, WORKSPACE_COLOURS, addDays, byDay, changeCue, colourOf, daysIn, isRoutine, itemsFor, parseDay, rangeFor, step } from "../lib/workspaces";
import type { View } from "../lib/workspaces";
import { useZone } from "../lib/zone";
import type { CalendarDoc, CalendarItem } from "../lib/workspaceTypes";
import { PlatformIcon } from "./calendar/Platform";
import { Reschedule } from "./social/parts";

const VIEWS: View[] = ["day", "week", "month"];
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MONTH_CELL_ITEMS = 2;

/** The boards colour a chip by what it is: purple posts, red reels, amber deadlines, blue schedules. */
const KIND_COLOUR: Record<string, string> = { post: "#895CFF", reel: "#FF4D5E", deadline: "#E8962E", trigger: "#2F8CFF" };

const ROUTINES_KEY = "calendar.showRoutines";
const readRoutines = (): boolean => {
  try { return window.localStorage.getItem(ROUTINES_KEY) === "1"; } catch { return false; }
};

const longDay = (day: string) => parseDay(day).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" });
const title = (view: View, anchor: string) =>
  view === "day" ? longDay(anchor) : parseDay(anchor).toLocaleDateString("en-US", { month: "short", year: "numeric" });

const clockOf = (iso: string | null, zone: string) =>
  iso ? new Date(iso).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", hour12: true, timeZone: zone }) : "";

function Chip({ item, zone, wide = false }: { item: CalendarItem; zone: string; wide?: boolean }) {
  const colour = KIND_COLOUR[item.kind] ?? "#2F8CFF";
  const time = clockOf(item.at, zone);
  return (
    <li
      className="rounded-md px-2 py-0.5 text-xs leading-tight text-white"
      style={{ background: `linear-gradient(160deg, ${colour}, ${colour}b0)`, boxShadow: `0 0 10px ${colour}66`, borderLeft: `3px solid ${colourOf(item.workspace)}` }}
      title={`${KIND_LABEL[item.kind]}${item.workspace_name ? ` · ${item.workspace_name}` : ""}: ${item.title}`}
    >
      {wide && <span className="block text-[10px] font-bold uppercase opacity-90">{time && `${time} `}{KIND_LABEL[item.kind]}</span>}
      <span className={`block font-semibold ${wide ? "" : "truncate"}`}>{item.title}</span>
      {wide && (
        <span className="block text-[11px] opacity-85">
          {item.workspace_name}{item.status ? ` · ${item.status}` : ""}{item.detail ? ` · ${item.detail}` : ""}
        </span>
      )}
    </li>
  );
}

function Grid({ view, from, to, items, today, anchor, zone, open, moved }: {
  zone: string; view: View; from: string; to: string; items: CalendarItem[]; today: string; anchor: string; open: (day: string) => void;
  moved: (message: string) => void;
}) {
  const days = daysIn(from, to);
  const grouped = byDay(items);
  if (view === "day") {
    const list = grouped.get(anchor) ?? [];
    return list.length ? (
      <ul className="space-y-2">
        {list.map((i) => (
          <Fragment key={i.id}>
            <Chip item={i} zone={zone} wide />
            {i.publication && i.can_reschedule && <li className="pl-2"><Reschedule publication={i.publication} done={moved} /></li>}
          </Fragment>
        ))}
      </ul>
    ) : <Empty>Nothing scheduled this day.</Empty>;
  }
  const month = parseDay(anchor).getMonth();
  return (
    <div className="scroll min-h-0 flex-1 overflow-x-auto">
      <div className="grid h-full min-w-[44rem] grid-cols-7 gap-px overflow-hidden rounded-xl border border-cyan/25 bg-cyan/15" style={{ gridTemplateRows: `auto repeat(${Math.ceil(days.length / 7)}, minmax(5.6rem, 1fr))` }}>
        {WEEKDAYS.map((d) => <div key={d} className="bg-[#0d2a46] px-2 py-2.5 text-center text-sm font-semibold text-ink">{d}</div>)}
        {days.map((day) => {
          const list = grouped.get(day) ?? [];
          const dim = view === "month" && parseDay(day).getMonth() !== month;
          const shown = view === "month" ? list.slice(0, MONTH_CELL_ITEMS) : list;
          return (
            <div key={day} className={`${view === "month" ? "min-h-[5.6rem]" : "min-h-[9rem]"} bg-navy-900/95 p-1.5 ${dim ? "opacity-40" : ""}`}>
              <button
                onClick={() => open(day)}
                aria-label={`Open ${day}`}
                className={`mb-1 grid h-6 min-w-6 place-items-center rounded-full px-1.5 text-xs font-semibold hover:bg-white/10 ${day === today ? "bg-cyan text-navy-950 shadow-[0_0_10px_#00BFFF]" : "text-ink-dim"}`}
              >
                {parseDay(day).getDate()}
              </button>
              <ul className="space-y-1">
                {shown.map((i) => <Chip key={i.id} item={i} zone={zone} wide={view === "week"} />)}
              </ul>
              {view === "month" && list.length > shown.length && (
                <button className="mt-1 text-[11px] text-cyan underline" onClick={() => open(day)}>+{list.length - shown.length} more</button>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** The board's right rail: the next seven days of items, each with its platform tile and date, and the way to create more. */
function Upcoming({ items, today, zone }: { items: CalendarItem[]; today: string; zone: string }) {
  const week = items.filter((i) => i.day >= today && i.day <= addDays(today, 6));
  const sorted = [...week].sort((a, b) => (a.day + (a.at ?? "")).localeCompare(b.day + (b.at ?? ""))).slice(0, 7);
  return (
    <Card title="Upcoming (This Week)" className="h-fit self-start">
      {sorted.length ? (
        <ul className="space-y-4">
          {sorted.map((i) => {
            const when = [parseDay(i.day).toLocaleDateString("en-US", { month: "short", day: "numeric" }), clockOf(i.at, zone)].filter(Boolean).join(", ");
            return (
              <li key={i.id} className="flex items-center gap-3">
                <PlatformIcon item={i} />
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold">{`${KIND_LABEL[i.kind]} - ${i.title}`}</p>
                  <p className="truncate text-xs text-ink-dim">{when}</p>
                </div>
              </li>
            );
          })}
        </ul>
      ) : (
        <Empty>Nothing coming up this week.</Empty>
      )}
      <Link to="/content" className="btn-glow mt-5 block rounded-xl px-5 py-3 text-center text-sm font-bold">+ Create Content</Link>
    </Card>
  );
}

/** Business posts, vlog schedules, job deadlines and triggers on one calendar, coloured by kind. */
export function Calendar() {
  const { overview, project, setProject, lastEvent } = useLive();
  const zone = useZone();
  const today = overview ? new Date(overview.now).toLocaleDateString("en-CA", { timeZone: zone }) : "";
  const [view, setView] = useState<View>("month");
  const [pinned, setAnchor] = useState("");
  const [routines, setRoutines] = useState(readRoutines);
  const flip = () => {
    const next = !routines;
    setRoutines(next);
    try { window.localStorage.setItem(ROUTINES_KEY, next ? "1" : "0"); } catch { /* not remembered */ }
  };
  const anchor = pinned || today;
  const range = anchor ? rangeFor(view, anchor) : null;
  const url = range ? `/api/calendar?from=${range.from}&to=${range.to}&workspace=${encodeURIComponent(project)}` : null;
  const { data, error, reload } = useResource<CalendarDoc>(url, changeCue(lastEvent), 120_000);
  const [moved, setMoved] = useState("");
  if (error && !data) return <Unavailable what="The calendar" error={error} />;
  const all = itemsFor(data?.items ?? [], project);
  const hidden = all.filter(isRoutine).length;
  const items = routines ? all : all.filter((i) => !isRoutine(i));
  const spaces = data?.workspaces ?? overview?.projects.map((p) => ({ key: p.key, name: p.name })) ?? [];

  return (
    <div className="flex min-h-[calc(100vh-14.5rem)] flex-col gap-4">
      <OfficeBackdrop />
      <div className="flex flex-wrap items-center gap-3">
        <div className="glass flex items-center gap-1 rounded-xl px-2 py-1.5">
          <button aria-label="Previous" className="rounded-lg px-3 py-1 text-lg hover:bg-white/10" onClick={() => anchor && setAnchor(step(view, anchor, -1))}>‹</button>
          <h2 className="min-w-[8rem] text-center font-display text-lg font-bold">{anchor && title(view, anchor)}</h2>
          <button aria-label="Next" className="rounded-lg px-3 py-1 text-lg hover:bg-white/10" onClick={() => anchor && setAnchor(step(view, anchor, 1))}>›</button>
        </div>
        <div role="group" aria-label="View" className="glass flex gap-1 rounded-xl p-1">
          {VIEWS.map((v) => (
            <button key={v} onClick={() => setView(v)} aria-pressed={view === v}
              className={`rounded-lg px-4 py-1.5 text-sm font-semibold capitalize ${view === v ? "btn-glow" : "text-ink-dim hover:text-ink"}`}>{v}</button>
          ))}
        </div>
        <button className="glass rounded-xl px-4 py-2 text-sm font-semibold hover:brightness-125" onClick={() => setAnchor("")}>Today</button>
      </div>
      <div role="group" aria-label="Workspace filter" className="flex flex-wrap gap-2 text-sm">
        <button aria-pressed={project === "all"} onClick={() => setProject("all")}
          className={`rounded-full border px-3 py-1 ${project === "all" ? "border-cyan text-cyan" : "border-white/10 text-ink-dim"}`}>All Workspaces</button>
        {spaces.map((s) => (
          <button key={s.key} aria-pressed={project === s.key} onClick={() => setProject(s.key)}
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 ${project === s.key ? "text-ink" : "border-white/10 text-ink-dim"}`}
            style={project === s.key ? { borderColor: colourOf(s.key) } : undefined}>
            <span className="h-2 w-2 rounded-full" style={{ background: WORKSPACE_COLOURS[s.key] ?? "#94A8BA" }} />{s.name}
          </button>
        ))}
        <button aria-pressed={routines} onClick={flip} title="Daily and weekday routines with no workspace, such as Morning or Gym"
          className={`ml-auto rounded-full border px-3 py-1 ${routines ? "border-cyan text-cyan" : "border-white/10 text-ink-dim"}`}>
          Show routines{!routines && hidden > 0 ? ` (${hidden} hidden)` : ""}
        </button>
      </div>
      <div className="grid flex-1 gap-4 xl:grid-cols-[minmax(0,1fr)_clamp(18rem,18vw,26rem)]">
        <Card className="flex flex-col">
          {!data || !range ? (
            <p className="text-sm text-ink-dim">Loading...</p>
          ) : (
            <>
              {(data.truncated?.length ?? 0) > 0 && (
                <p role="status" className="mb-3 text-sm text-warn">Only the newest {data.truncated.join(" and ")} were checked; this view may be missing older items.</p>
              )}
              {items.length === 0 && <p className="mb-3 text-sm text-ink-dim">Nothing on the calendar for this range{!routines && hidden > 0 ? " (routines are hidden)" : ""}{project !== "all" ? " in this workspace" : ""}.</p>}
              {moved && <p role="status" className="mb-3 text-sm text-ok">{moved}</p>}
              <Grid view={view} from={data.from} to={data.to} items={items} today={today} anchor={anchor} zone={zone}
                open={(day) => { setAnchor(day); setView("day"); }} moved={(m) => { setMoved(m); reload(); }} />
            </>
          )}
        </Card>
        {today && <Upcoming items={items} today={today} zone={zone} />}
      </div>
      <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-dim">
        {Object.entries(KIND_LABEL).map(([k, v]) => (
          <span key={k} className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: KIND_COLOUR[k] }} />{v}</span>
        ))}
        <span>Left edge = workspace colour. {routines ? "Routines are shown." : "Daily and weekday routines are hidden."} One-time and workspace items always show; scheduled triggers show only under All Workspaces.</span>
      </p>
    </div>
  );
}

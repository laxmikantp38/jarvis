import { Link, useSearchParams } from "react-router-dom";
import { PillTabs } from "../components/PillTabs";
import type { ReactNode } from "react";
import { Card, Empty } from "../components/ui";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import { RANGES, change, compact, money, rangeOf, reportUrl } from "../lib/reports";
import type { ReportDoc } from "../lib/reports";
import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { ICON, Svg } from "./command/parts";
import { Goals } from "./reports/Goals";
import { Decisions, Experiments, Review } from "./reports/Judgement";
import { Money } from "./reports/Money";
import { TopPerformers, TrendChart, WorkspaceDonut } from "./reports/Charts";

const TABS = [
  ["overview", "Overview"],
  ["goals", "Goals"],
  ["money", "Money"],
  ["decisions", "Decisions"],
  ["experiments", "Experiments"],
  ["review", "Weekly review"],
] as const;
type Tab = (typeof TABS)[number][0];

const isTab = (value: string | null): value is Tab => TABS.some(([id]) => id === value);

/** Job events and model calls change these numbers; anything else waits for the minute poll. */
const WORK_EVENTS = /^(task\.|agent\.)/;

const TILE_COLOUR = { cyan: "#20D98A", violet: "#895CFF", ok: "#00BFFF", warn: "#FFB547" } as const;
const TILE_ICON = { cyan: ICON.check, ok: ICON.shield, violet: ICON.play, warn: ICON.chip } as const;

/** A board KPI tile: icon, the big number, its label and its change against the range before. */
function Tile({ label, value, hint, tone, delta }: {
  label: string; value: ReactNode; hint: string | undefined; tone: keyof typeof TILE_COLOUR; delta: { text: string; up: boolean } | null;
}) {
  const c = TILE_COLOUR[tone];
  return (
    <div
      className="glass flex min-w-0 flex-col items-center px-3 py-3.5 text-center"
      style={{ borderColor: c, background: `linear-gradient(165deg, ${c}4d, ${c}14 65%, transparent), #0a1a2e`, boxShadow: `0 0 22px ${c}66, inset 0 0 26px ${c}26` }}
    >
      <span style={{ color: c, filter: `drop-shadow(0 0 6px ${c})` }}><Svg d={TILE_ICON[tone]} size={22} /></span>
      <p className="mt-1 font-display text-[30px] font-extrabold leading-none">{value}</p>
      <p className="mt-1.5 text-[13px] font-medium">{label}</p>
      {delta && (
        <span className={`mt-1 text-[12px] font-bold ${delta.up ? "text-ok" : "text-bad"}`} title="Against the range just before this one">
          {delta.up ? "▲" : "▼"} {delta.text.replace(/^[+-]/, "")}
        </span>
      )}
      {hint && <p className="mt-0.5 text-[11px] text-ink-dim">{hint}</p>}
    </div>
  );
}

function Overview({ days, project }: { days: number; project: string }) {
  const { lastEvent } = useLive();
  const cue = lastEvent && WORK_EVENTS.test(lastEvent.type) ? lastEvent.id : null;
  const { data, error, loading } = useResource<ReportDoc>(reportUrl(days, project), cue, 60_000);
  if (!data) {
    return <Card title="Overview"><Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty></Card>;
  }
  const k = data.kpis;
  return (
    <div className="space-y-4">
      {error && <p role="alert" className="text-sm text-warn">Could not refresh: {error}</p>}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <Tile
          label="Tasks Completed"
          value={k.tasks_completed}
          hint={k.tasks_failed ? `${k.tasks_failed} failed in the same range` : "none failed"}
          tone="cyan"
          delta={change(k.tasks_completed, data.previous?.tasks_completed)}
        />
        <Tile
          label="QA Pass Rate"
          value={k.qa_completion_rate === null ? "-" : `${k.qa_completion_rate}%`}
          hint={k.qa_runs ? `of ${k.qa_runs} QA jobs that finished` : "no QA job finished in this range"}
          tone="ok"
          delta={change(k.qa_completion_rate, data.previous?.qa_completion_rate, true)}
        />
        <Tile
          label="Videos Generated"
          value={k.videos_made}
          hint={k.videos_made ? undefined : "none made in this range"}
          tone="violet"
          delta={change(k.videos_made, data.previous?.videos_made)}
        />
        <Tile
          label="AI API Usage"
          value={money(k.model_cost_usd)}
          hint={`${compact(k.model_calls)} calls · ${compact(k.model_tokens)} tokens`}
          tone="warn"
          delta={null}
        />
        <div className="glass flex min-w-0 flex-col items-center px-3 py-3.5 text-center" style={{ borderColor: "#FF7A45", background: "linear-gradient(165deg, #FF7A454d, #FF7A4514 65%, transparent), #0a1a2e", boxShadow: "0 0 22px #FF7A4566, inset 0 0 26px #FF7A4526" }}>
          <span style={{ color: "#FF7A45" }}><Svg d={ICON.bolt} size={22} /></span>
          <p className="mt-1 font-display text-[30px] font-extrabold leading-none">&mdash;</p>
          <p className="mt-1.5 text-[13px] font-medium">Impressions</p>
          <p className="mt-0.5 text-[11px] text-ink-dim"><Link to="/settings" className="text-cyan underline">Connect</Link> a social account</p>
        </div>
      </div>
      {data.empty && (
        <Card><Empty>Nothing happened in this range for this selection. Work done by the team appears here as it finishes.</Empty></Card>
      )}
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1.1fr)_minmax(0,1fr)]">
        <TrendChart trend={data.trend} />
        <WorkspaceDonut rows={data.by_workspace} />
        <TopPerformers rows={data.performers} />
      </div>
    </div>
  );
}

/** Reports & Analytics: the range and workspace for the numbers, and the old money and judgement pages as tabs. */
export function Reports() {
  const [params, setParams] = useSearchParams();
  const asked = params.get("tab");
  const tab: Tab = isTab(asked) ? asked : "overview";
  const days = rangeOf(params.get("days"));
  const { project, overview } = useLive();
  const projectName = overview?.projects.find((p) => p.key === project)?.name;

  const pick = (next: Tab) => {
    const keep = new URLSearchParams(params);
    if (next === "overview") keep.delete("tab");
    else keep.set("tab", next);
    setParams(keep, { replace: true });
  };
  const setDays = (value: number) => {
    const keep = new URLSearchParams(params);
    keep.set("days", String(value));
    setParams(keep, { replace: true });
  };

  return (
    <>
    <OfficeBackdrop />
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        {tab === "overview" && (
          <label className="flex items-center gap-2 text-sm text-ink-dim">
            <span className="sr-only">Range</span>
            <select
              className="glass rounded-xl px-4 py-2 text-sm font-semibold text-ink"
              value={days}
              onChange={(e) => setDays(Number(e.target.value))}
              aria-label="Range"
            >
              {RANGES.map((r) => <option key={r} value={r}>Last {r} Days</option>)}
            </select>
          </label>
        )}
        <PillTabs label="Reports" tabs={TABS} value={tab} onPick={pick} />
      </div>
      <p className="text-sm text-ink-dim">
        {tab === "overview"
          ? `Work, quality and cost for ${projectName ?? "all workspaces"}, from real jobs and model calls.`
          : "Goals, money, decisions and experiments, from your own records."}
      </p>
      {tab === "overview" && <Overview days={days} project={project} />}
      {tab === "goals" && <Goals />}
      {tab === "money" && <Money />}
      {tab === "decisions" && <Decisions />}
      {tab === "experiments" && <Experiments />}
      {tab === "review" && <Review />}
    </div>
    </>
  );
}

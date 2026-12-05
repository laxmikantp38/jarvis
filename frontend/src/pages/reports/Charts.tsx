import { useEffect, useRef, useState } from "react";
import { Face, usePhotos } from "../../components/Face";
import { ICON } from "../command/parts";
import { Card, Empty } from "../../components/ui";
import { colourOf } from "../../lib/workspaces";
import { PLOT, areaPath, axis, linePath, pointsOf, shortDay, slicesOf } from "../../lib/reports";
import type { Performer, TrendPoint, WorkspaceCount } from "../../lib/reports";

const SLICE_COLOURS = ["#00BFFF", "#895CFF", "#20D98A", "#FFB547", "#FF4D5E", "#7fdcff"];
const sliceColour = (key: string, index: number) =>
  key === "none" ? "#94A8BA" : colourOf(key) !== "#94A8BA" ? colourOf(key) : SLICE_COLOURS[index % SLICE_COLOURS.length];

/** The size of the box a chart fills, so the drawing is made at that size and its text stays readable. */
function useSize() {
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(([entry]) => setSize({ w: Math.round(entry.contentRect.width), h: Math.round(entry.contentRect.height) }));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  return { box, size };
}

/** Tasks finished per day as an area chart: hand-drawn SVG from the server's own daily counts. */
export function TrendChart({ trend }: { trend: TrendPoint[] }) {
  const { box, size } = useSize();
  const plot = size.w > 200 && size.h > 120 ? { ...PLOT, left: 44, width: size.w, height: size.h } : PLOT;
  const total = trend.reduce((sum, p) => sum + p.completed, 0);
  if (!total) {
    return (
      <Card icon={ICON.bars} accent="#00BFFF" title="Task Completion Trend">
        <Empty>No task finished in this range yet.</Empty>
      </Card>
    );
  }
  const { max, ticks } = axis(Math.max(...trend.map((p) => p.completed)));
  const points = pointsOf(trend.map((p) => p.completed), max, plot);
  const base = plot.height - plot.bottom;
  const last = trend.length - 1;
  const labelled = new Set([0, 1, 2, 3, 4].map((n) => Math.round((last * n) / 4)));
  const failedTotal = trend.reduce((sum, p) => sum + p.failed, 0);
  const failedPoints = pointsOf(trend.map((p) => p.failed), max, plot);
  return (
    <Card icon={ICON.bars} accent="#00BFFF" title="Task Completion Trend" aside={<span className="text-xs text-ink-dim">{total} finished{failedTotal > 0 ? ` · ${failedTotal} failed (dashed)` : ""}</span>}>
      <div ref={box} className="h-[clamp(12rem,24vh,22rem)]">
      <svg
        viewBox={`0 0 ${plot.width} ${plot.height}`}
        role="img"
        aria-label={`Tasks completed per day over ${trend.length} days, ${total} in all`}
        className="block h-full w-full"
      >
        <defs>
          <linearGradient id="trend-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#00BFFF" stopOpacity="0.45" />
            <stop offset="100%" stopColor="#00BFFF" stopOpacity="0" />
          </linearGradient>
        </defs>
        {ticks.map((t) => {
          const y = plot.top + (base - plot.top) * (1 - t / max);
          return (
            <g key={t}>
              <line x1={plot.left} x2={plot.width - plot.right} y1={y} y2={y} stroke="#ffffff14" />
              <text x={plot.left - 6} y={y + 3} textAnchor="end" fontSize={plot === PLOT ? 19 : 13} fill="#94A8BA">{t}</text>
            </g>
          );
        })}
        <path d={areaPath(points, plot)} fill="url(#trend-fill)" />
        {failedTotal > 0 && (
          <path d={linePath(failedPoints)} fill="none" stroke="#FF4D5E" strokeWidth="1.5" strokeDasharray="4 3" strokeLinejoin="round" />
        )}
        <path d={linePath(points)} fill="none" stroke="#00BFFF" strokeWidth="2.5" strokeLinejoin="round" style={{ filter: "drop-shadow(0 0 4px #00BFFF)" }} />
        {points.map((p, i) => (
          <circle key={trend[i].day} cx={p.x} cy={p.y} r={trend[i].completed ? 3 : 0} fill="#00BFFF">
            <title>{`${shortDay(trend[i].day)}: ${trend[i].completed} completed${trend[i].failed ? `, ${trend[i].failed} failed` : ""}`}</title>
          </circle>
        ))}
        {trend.map((p, i) =>
          labelled.has(i) ? (
            <text key={p.day} x={points[i].x} y={plot.height - 8} textAnchor={i === 0 ? "start" : i === trend.length - 1 ? "end" : "middle"} fontSize={plot === PLOT ? 19 : 13} fill="#94A8BA">
              {shortDay(p.day)}
            </text>
          ) : null,
        )}
      </svg>
      </div>
    </Card>
  );
}

const RADIUS = 52;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

/** Completed tasks split by workspace: a donut with its legend. */
export function WorkspaceDonut({ rows }: { rows: WorkspaceCount[] }) {
  const slices = slicesOf(rows);
  const total = slices.reduce((sum, s) => sum + s.value, 0);
  if (!total) {
    return (
      <Card icon={ICON.layers} accent="#895CFF" title="Tasks by Project">
        <Empty>Nothing finished in this range, so there is nothing to split.</Empty>
      </Card>
    );
  }
  return (
    <Card icon={ICON.layers} accent="#895CFF" title="Tasks by Project">
      <div className="flex flex-wrap items-center justify-center gap-6">
        <svg viewBox="0 0 140 140" role="img" aria-label={`${total} tasks by workspace`} className="aspect-square h-[clamp(9rem,22vh,18rem)] shrink-0">
          <g transform="rotate(-90 70 70)">
            {slices.map((s, i) => (
              <circle
                key={s.key}
                cx="70"
                cy="70"
                r={RADIUS}
                fill="none"
                stroke={sliceColour(s.key, i)}
                strokeWidth="18"
                strokeDasharray={`${Math.max(s.length * CIRCUMFERENCE - (slices.length > 1 ? 1.5 : 0), 0.5)} ${CIRCUMFERENCE}`}
                strokeDashoffset={-s.start * CIRCUMFERENCE}
              >
                <title>{`${s.name}: ${s.value} (${s.percent}%)`}</title>
              </circle>
            ))}
          </g>
          <text x="70" y="68" textAnchor="middle" fontSize="24" fontWeight="800" fill="#F5F8FC">{total}</text>
          <text x="70" y="86" textAnchor="middle" fontSize="9" fill="#94A8BA">Total</text>
        </svg>
        <ul className="min-w-[8rem] flex-1 space-y-1.5 text-sm">
          {slices.map((s, i) => (
            <li key={s.key} className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: sliceColour(s.key, i) }} aria-hidden />
              <span className="min-w-0 flex-1 truncate">{s.name}</span>
              <span className="font-semibold">{s.percent}%</span>
            </li>
          ))}
        </ul>
      </div>
    </Card>
  );
}

/** Who finished the most, with the share of their finished jobs that succeeded. */
export function TopPerformers({ rows }: { rows: Performer[] }) {
  const photos = usePhotos();
  const most = Math.max(1, ...rows.map((r) => r.completed));
  return (
    <Card icon={ICON.people} accent="#20D98A" title="Top Performance (AI Team)">
      {rows.length ? (
        <ul className="space-y-3">
          {rows.map((r) => (
            <li key={r.key} className="flex items-center gap-3">
              <Face who={r} photo={photos.get(r.key)} />
              <div className="min-w-0 flex-1">
                <p className="flex items-baseline justify-between gap-2 text-sm">
                  <span className="truncate font-semibold">{r.name} <span className="text-xs font-normal text-ink-dim">{r.completed} done</span></span>
                  <span className="shrink-0 font-display font-bold">{r.success_rate}%</span>
                </p>
                <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-white/10" aria-hidden>
                  <div className="h-full rounded-full" style={{ width: `${(100 * r.completed) / most}%`, background: r.colour || "#00BFFF" }} />
                </div>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <Empty>No employee finished a job in this range.</Empty>
      )}
    </Card>
  );
}

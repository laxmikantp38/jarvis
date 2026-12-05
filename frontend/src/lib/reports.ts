/** Reports & Analytics: the documents the server sends, and the arithmetic behind the charts. */

export const RANGES = [7, 30, 90] as const;
export type Range = (typeof RANGES)[number];
export const DEFAULT_RANGE: Range = 30;

export interface TrendPoint {
  day: string;
  completed: number;
  failed: number;
}

export interface WorkspaceCount {
  key: string;
  name: string;
  completed: number;
}

export interface Performer {
  key: string;
  name: string;
  initials: string;
  colour: string;
  completed: number;
  failed: number;
  success_rate: number;
}

export interface ReportDoc {
  range: number;
  ranges: number[];
  project: string;
  since: string;
  kpis: {
    tasks_completed: number;
    tasks_failed: number;
    qa_runs: number;
    qa_completion_rate: number | null;
    videos_made: number;
    model_calls: number;
    model_tokens: number;
    model_cost_usd: number;
  };
  /** The same headline figures for the equal-length range just before this one (older servers omit it). */
  previous?: { tasks_completed: number; qa_completion_rate: number | null; videos_made: number };
  trend: TrendPoint[];
  by_workspace: WorkspaceCount[];
  performers: Performer[];
  empty: boolean;
  zone: string;
}

export interface GoalRow {
  key: string;
  name: string;
  parent: string;
  type: string;
  unit: string;
  allocated: boolean;
  target: string;
  target_input: number | null;
  current: string;
  progress: number | null;
  deadline: string;
  days_left: number;
  status: string;
  verdict: string;
  confidence: string;
  limiting_factor: string;
  pace: { needed_per_month: string; running_per_month: string; projected: string; gap: string } | null;
}

export interface GoalsDoc {
  goals: GoalRow[];
  explanation: string;
  configured: boolean;
}

export interface MoneyRecord {
  id: string;
  amount: string;
  amount_inr: number;
  occurred_on: string;
  note: string;
  stream?: string;
  certainty?: string;
  probability?: number;
  category?: string;
  project?: string;
  recurrence?: string;
}

export interface MoneyDoc {
  position: {
    gross: string;
    spent: string;
    net: string;
    loss_making: boolean;
    burn: string;
    pipeline: string;
    slipped: number;
  };
  projects: { key: string; gross: string; spent: string; net: string }[];
  warnings: string[];
  earnings: MoneyRecord[];
  expenses: MoneyRecord[];
  options: { streams: string[]; certainties: string[]; categories: string[]; recurrences: string[]; projects: string[] };
}

export interface DecisionRow {
  id: string;
  statement: string;
  reasoning: string;
  decided_on: string;
  revisit: string;
  status: string;
  still_holds: boolean;
  note: string;
}

export interface ExperimentRow {
  id: string;
  hypothesis: string;
  metric: string;
  baseline: string;
  target: string;
  started_on: string;
  ends_on: string;
  phase: string;
  result: string;
  conclusion: string;
  learned: string;
}

export interface ReviewDoc {
  week_of: string;
  sections: { heading: string; lines: string[]; unknown: string }[];
  focus: string[];
}

export const reportUrl = (days: number, project: string): string =>
  `/api/reports?days=${days}&project=${encodeURIComponent(project)}`;

/** A range the page offers; anything else (a hand-edited address) falls back to the default. */
export function rangeOf(raw: string | null): Range {
  const n = Number(raw);
  return (RANGES as readonly number[]).includes(n) ? (n as Range) : DEFAULT_RANGE;
}

/** The axis maximum and its tick values for whole-number counts: 0..4 steps, never fractional. */
export function axis(highest: number): { max: number; ticks: number[] } {
  const top = Math.max(1, Math.ceil(highest));
  const step = top <= 4 ? 1 : Math.ceil(top / 4);
  const max = step * Math.ceil(top / step);
  const ticks: number[] = [];
  for (let v = 0; v <= max; v += step) ticks.push(v);
  return { max, ticks };
}

export interface Plot {
  width: number;
  height: number;
  left: number;
  right: number;
  top: number;
  bottom: number;
}

export const PLOT: Plot = { width: 960, height: 250, left: 34, right: 12, top: 14, bottom: 28 };

/** Where each value sits in the plot; a single point is centred rather than pinned to the edge. */
export function pointsOf(values: number[], max: number, plot: Plot = PLOT): { x: number; y: number }[] {
  const inner = { w: plot.width - plot.left - plot.right, h: plot.height - plot.top - plot.bottom };
  return values.map((v, i) => ({
    x: plot.left + (values.length === 1 ? inner.w / 2 : (inner.w * i) / (values.length - 1)),
    y: plot.top + inner.h - (inner.h * Math.min(v, max)) / max,
  }));
}

export function linePath(points: { x: number; y: number }[]): string {
  return points.map((p, i) => `${i ? "L" : "M"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
}

export function areaPath(points: { x: number; y: number }[], plot: Plot = PLOT): string {
  if (!points.length) return "";
  const base = plot.height - plot.bottom;
  return `${linePath(points)} L${points[points.length - 1].x.toFixed(1)},${base} L${points[0].x.toFixed(1)},${base} Z`;
}

export interface Slice {
  key: string;
  name: string;
  value: number;
  percent: number;
  /** Where the arc starts and how long it is, as fractions of the circle. */
  start: number;
  length: number;
}

/** Donut slices from the counts; zero counts are left out and the rest add up to the whole circle. */
export function slicesOf(rows: { key: string; name: string; completed: number }[]): Slice[] {
  const kept = rows.filter((r) => r.completed > 0);
  const total = kept.reduce((sum, r) => sum + r.completed, 0);
  const percents = wholePercents(kept.map((r) => r.completed));
  let start = 0;
  return kept.map((r, i) => {
    const length = r.completed / total;
    const slice = { key: r.key, name: r.name, value: r.completed, percent: percents[i], start, length };
    start += length;
    return slice;
  });
}

/** Whole percentages that always add up to 100: the largest remainders take the leftover points. */
export function wholePercents(counts: number[]): number[] {
  const total = counts.reduce((sum, n) => sum + n, 0);
  if (!total) return counts.map(() => 0);
  const exact = counts.map((n) => (100 * n) / total);
  const floors = exact.map(Math.floor);
  let left = 100 - floors.reduce((sum, n) => sum + n, 0);
  const order = exact.map((x, i) => [x - Math.floor(x), i] as const).sort((a, b) => b[0] - a[0] || a[1] - b[1]);
  for (const [, i] of order) {
    if (left-- <= 0) break;
    floors[i] += 1;
  }
  return floors;
}

export const money = (usd: number): string => (usd < 1 ? `$${usd.toFixed(4)}` : `$${usd.toFixed(2)}`);

export const compact = (n: number): string =>
  n >= 1_000_000 ? `${(n / 1_000_000).toFixed(1)}M` : n >= 1000 ? `${(n / 1000).toFixed(1)}K` : String(n);

export function shortDay(day: string): string {
  const [y, m, d] = day.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

/** Goals as a tree: roots first, each followed by its children. */
export function goalTree(goals: GoalRow[]): { goal: GoalRow; depth: number }[] {
  const known = new Set(goals.map((g) => g.key));
  const out: { goal: GoalRow; depth: number }[] = [];
  const walk = (parent: string, depth: number) => {
    for (const goal of goals.filter((g) => (g.parent && known.has(g.parent) ? g.parent : "") === parent)) {
      out.push({ goal, depth });
      walk(goal.key, depth + 1);
    }
  };
  walk("", 0);
  return out;
}

export const VERDICT_TONE: Record<string, string> = {
  ahead: "ok",
  "on-track": "ok",
  behind: "warn",
  "unreachable-under-current-assumptions": "bad",
  "insufficient-history": "dim",
  "no-target": "dim",
};

export const verdictWord = (verdict: string): string =>
  verdict.replace("-under-current-assumptions", "").replace(/-/g, " ");

/** A change chip's text and direction against the range before, or null when there is nothing to compare with. */
export function change(current: number | null, before: number | null | undefined, points = false): { text: string; up: boolean } | null {
  if (current === null || before === null || before === undefined) return null;
  if (points) {
    const diff = Math.round((current - before) * 10) / 10;
    return { text: `${diff >= 0 ? "+" : ""}${diff}%`, up: diff >= 0 };
  }
  if (before === 0) return null;
  const pct = Math.round((100 * (current - before)) / before);
  return { text: `${pct >= 0 ? "+" : ""}${pct}%`, up: pct >= 0 };
}

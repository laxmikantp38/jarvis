import { useState } from "react";
import { Table, stamp } from "../../components/kit";
import { Badge, Card, Empty } from "../../components/ui";
import { evalCompareUrl } from "../../lib/api";
import { useResource } from "../../lib/resource";
import type { BenchStats, EvalCompare, EvalRunSummary } from "../../lib/types";
import { ICON } from "../command/parts";

const MIN_PICK = 2;
const MAX_PICK = 4;

const pct = (rate: number) => `${Math.round(rate * 100)}%`;
const modelOf = (run: { model: string }) => run.model || "routing (no forced model)";

/** The file of the newest run for each forced model, so the latest result per model stands out. */
export function newestPerModel(runs: EvalRunSummary[]): Set<string> {
  const best = new Map<string, EvalRunSummary>();
  for (const run of runs) {
    const key = run.model || "";
    const held = best.get(key);
    if (!held || (run.started_at || run.file) > (held.started_at || held.file)) best.set(key, run);
  }
  return new Set([...best.values()].map((r) => r.file));
}

function Rate({ rate }: { rate: number }) {
  return (
    <span className="flex items-center gap-2">
      <span className="w-9 text-right">{pct(rate)}</span>
      <span aria-hidden className="h-1.5 w-16 overflow-hidden rounded-full bg-white/10">
        <span className="block h-full rounded-full bg-ok" style={{ width: pct(rate) }} />
      </span>
    </span>
  );
}

function Section({ title, names, stats }: { title: string; names: string[]; stats: (BenchStats | null)[] }) {
  return (
    <div className="space-y-1">
      <h3 className="label">{title}</h3>
      <Table heads={["Run", "Passed", "Pass rate", "Avg latency", "Tokens", "Cost", "Tool reliability", "Errors"]}>
        {names.map((name, i) => {
          const s = stats[i];
          return (
            <tr key={`${name}${i}`}>
              <td className="px-2 py-2">{name}</td>
              {s ? (
                <>
                  <td className="px-2 py-2">{s.passed}/{s.cases}</td>
                  <td className="px-2 py-2"><Rate rate={s.pass_rate} /></td>
                  <td className="px-2 py-2">{s.avg_latency_s}s</td>
                  <td className="px-2 py-2">{s.tokens.toLocaleString("en-IN")}</td>
                  <td className="px-2 py-2">{s.cost}</td>
                  <td className="px-2 py-2">{s.tool_cases ? `${s.tool_ok}/${s.tool_cases}` : "-"}</td>
                  <td className="px-2 py-2">{s.errors}</td>
                </>
              ) : (
                <td colSpan={7} className="px-2 py-2 text-ink-dim">no cases in this run</td>
              )}
            </tr>
          );
        })}
      </Table>
    </div>
  );
}

function Comparison({ files }: { files: string[] }) {
  const { data, error, loading } = useResource<EvalCompare>(evalCompareUrl(files));
  if (error) {
    return <Card title="Comparison"><p role="alert" className="text-sm text-bad">A chosen run is missing or could not be read ({error}). Refresh the list and choose again.</p></Card>;
  }
  if (loading || !data) return <p className="text-sm text-ink-dim">Comparing...</p>;
  const names = (data.runs ?? []).map((r) => `${r.label} · ${modelOf(r)}${r.partial ? " (partial)" : ""}`);
  return (
    <Card icon={ICON.bars} accent="#895CFF" title="Comparison" sub="The same cases, side by side">
      <div className="space-y-4">
        <Section title="Overall" names={names} stats={data.overall ?? []} />
        {Object.entries(data.by_category ?? {}).map(([category, stats]) => (
          <Section key={category} title={category} names={names} stats={stats} />
        ))}
      </div>
    </Card>
  );
}

/** Saved evaluation runs, and two to four of them compared per category and overall. */
export function Evaluations({ zone }: { zone: string }) {
  const { data, error, loading } = useResource<{ runs?: EvalRunSummary[] }>("/api/eval/runs");
  const [picked, setPicked] = useState<string[]>([]);
  const runs = Array.isArray(data?.runs) ? data.runs : [];
  const newest = newestPerModel(runs);
  const toggle = (file: string) =>
    setPicked((now) => (now.includes(file) ? now.filter((f) => f !== file) : now.length >= MAX_PICK ? now : [...now, file]));
  const ready = picked.length >= MIN_PICK;

  if (error && !data) return <Card title="Evaluations unavailable"><Empty>{error}</Empty></Card>;
  if (loading && !data) return <p className="text-sm text-ink-dim">Loading...</p>;
  return (
    <div className="space-y-4">
      <Card icon={ICON.check} accent="#00BFFF" title="Evaluation runs" sub={`Choose ${MIN_PICK} to ${MAX_PICK} runs to compare`}>
        {runs.length === 0 ? (
          <Empty>No evaluation runs yet. Runs are saved by `eval` and `eval bench` on the command line.</Empty>
        ) : (
          <Table heads={["", "Label", "Date", "Forced model", "Cases", "Pass rate"]}>
            {runs.map((r) => {
              const on = picked.includes(r.file);
              const full = !on && picked.length >= MAX_PICK;
              return (
                <tr key={r.file} className={newest.has(r.file) ? "bg-cyan/5" : undefined}>
                  <td className="px-2 py-2">
                    <input type="checkbox" checked={on} disabled={full} onChange={() => toggle(r.file)} aria-label={`Compare ${r.label}`} />
                  </td>
                  <td className="px-2 py-2">
                    {r.label}
                    {r.partial && <span className="ml-1 text-xs text-warn">(partial)</span>}
                    {newest.has(r.file) && <span className="ml-2"><Badge tone="cyan">newest for this model</Badge></span>}
                  </td>
                  <td className="px-2 py-2 whitespace-nowrap">{r.started_at ? stamp(r.started_at, zone) : "-"}</td>
                  <td className="px-2 py-2">{modelOf(r)}</td>
                  <td className="px-2 py-2">{r.cases}</td>
                  <td className="px-2 py-2"><Rate rate={r.pass_rate} /></td>
                </tr>
              );
            })}
          </Table>
        )}
      </Card>
      {ready ? <Comparison files={picked} /> : runs.length > 0 && <p className="text-sm text-ink-dim">Choose {MIN_PICK - picked.length} more run{MIN_PICK - picked.length === 1 ? "" : "s"} to compare.</p>}
    </div>
  );
}

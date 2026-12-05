import { Table, ago, money, stamp } from "../../components/kit";
import { Badge, Card, Empty } from "../../components/ui";
import { ICON, Tile } from "../command/parts";
import type { AiUsage, ModelHealth, UsageLine } from "../../lib/types";

const num = (n: number) => n.toLocaleString("en-IN");

function Lines({ title, lines, first }: { title: string; lines: UsageLine[]; first: string }) {
  return (
    <Card icon={ICON.bars} accent="#00BFFF" title={title}>
      {lines.length ? (
        <Table heads={[first, "Calls", "Tokens in", "Tokens out", "Cost"]}>
          {lines.map((l) => (
            <tr key={l.key}>
              <td className="px-2 py-2">{l.name}</td>
              <td className="px-2 py-2">{l.calls}</td>
              <td className="px-2 py-2">{num(l.input_tokens)}</td>
              <td className="px-2 py-2">{num(l.output_tokens)}</td>
              <td className="px-2 py-2">{money(l.cost_usd)}</td>
            </tr>
          ))}
        </Table>
      ) : (
        <Empty>No calls yet today. Usage appears after the first turn.</Empty>
      )}
    </Card>
  );
}

export function Usage({ usage, zone }: { usage: AiUsage; zone: string }) {
  const t = usage.totals;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-3 gap-3 sm:max-w-xl">
        <Tile icon={ICON.bolt} tone="#00BFFF" value={t.calls} label="Calls today" />
        <Tile icon={ICON.chip} tone="#895CFF" value={num(t.tokens)} label="Tokens" />
        <Tile icon={ICON.bars} tone="#FFB547" value={money(t.cost_usd)} label="Cost" />
      </div>
      <p className="text-sm text-ink-dim">Today: {t.calls} calls, {num(t.tokens)} tokens, {money(t.cost_usd)}. A model with no price counts as $0.</p>
      <div className="grid gap-4 xl:grid-cols-2">
        <Lines title="Today by employee" lines={usage.by_member} first="Employee" />
        <Lines title="Today by model" lines={usage.by_model} first="Model" />
      </div>
      <Card icon={ICON.clock} accent="#895CFF" title="Last 20 attempts">
        {usage.recent.length ? (
          <Table heads={["At", "Who", "Model", "Outcome", "Time", "Tokens in / out", "Cost", "After", "Error"]}>
            {usage.recent.map((a, i) => (
              <tr key={`${a.at}${i}`} className="align-top">
                <td className="px-2 py-2 whitespace-nowrap">{stamp(a.at, zone)}</td>
                <td className="px-2 py-2">{a.member_name}</td>
                <td className="px-2 py-2">{a.model}</td>
                <td className="px-2 py-2"><Badge tone={a.outcome === "ok" ? "ok" : "bad"}>{a.outcome}</Badge></td>
                <td className="px-2 py-2">{(a.latency_ms / 1000).toFixed(1)}s</td>
                <td className="px-2 py-2">{num(a.input_tokens)} / {num(a.output_tokens)}</td>
                <td className="px-2 py-2">{a.priced ? money(a.cost_usd) : "no price"}</td>
                <td className="px-2 py-2">{a.fallback_from}</td>
                <td className="px-2 py-2 text-xs text-bad">{a.error}</td>
              </tr>
            ))}
          </Table>
        ) : (
          <Empty>Nothing recorded. No model has been tried.</Empty>
        )}
      </Card>
    </div>
  );
}

const LISTED = { true: "yes", false: "no", null: "unknown" } as const;

export function Health({ rows }: { rows: ModelHealth[] }) {
  return (
    <Card icon={ICON.shield} accent="#20D98A" title="Model health">
      {rows.length ? (
        <Table heads={["Model", "State", "Last outcome", "Last success", "Failures (1h)", "Listed by provider", "Limit"]}>
          {rows.map((r) => (
            <tr key={`${r.provider}:${r.model}`}>
              <td className="px-2 py-2">{r.provider}:{r.model}</td>
              <td className="px-2 py-2"><Badge tone={r.enabled ? "ok" : "dim"}>{r.enabled ? "on" : "off"}</Badge></td>
              <td className="px-2 py-2">{r.last_outcome || "-"}</td>
              <td className="px-2 py-2">{ago(r.last_ok_at)}</td>
              <td className="px-2 py-2">{r.failures_last_hour}</td>
              <td className="px-2 py-2">{LISTED[String(r.listed) as keyof typeof LISTED]}</td>
              <td className="px-2 py-2">{r.timeout_s}s</td>
            </tr>
          ))}
        </Table>
      ) : (
        <Empty>No chat models. Register one under Models.</Empty>
      )}
    </Card>
  );
}

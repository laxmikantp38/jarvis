import { useState } from "react";
import { Action } from "../../components/Action";
import { Form } from "../../components/Form";
import { FIELD, Table, money } from "../../components/kit";
import { Switch } from "../../components/Switch";
import { Badge, Card, Empty, Progress } from "../../components/ui";
import { change } from "../../lib/api";
import { useResource } from "../../lib/resource";
import type { AiBudgets, BudgetLine, BudgetScope, SpendLine } from "../../lib/types";
import { ICON } from "../command/parts";

const SCOPES: [BudgetScope, string][] = [
  ["global", "All AI use"],
  ["provider", "Provider"],
  ["model", "Model"],
  ["member", "Employee"],
  ["workspace", "Workspace"],
];
const SCOPE_NAME = Object.fromEntries(SCOPES) as Record<BudgetScope, string>;
const STATE = {
  ok: ["ok", "under budget", "#20D98A"],
  alert: ["warn", "near the limit", "#FFB547"],
  reached: ["bad", "limit reached", "#FF5C7A"],
} as const;

function FreeOnly({ on, done }: { on: boolean; done: (m: string) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const flip = async () => {
    setBusy(true);
    setError("");
    const result = await change("POST", "/api/ai/budgets/free-only", { on: !on });
    setBusy(false);
    if (result.ok) done(result.message);
    else setError(result.message);
  };
  return (
    <Card icon={ICON.shield} accent="#20D98A" title="Free-only mode"
      aside={<Switch on={on} label="Free-only mode" onFlip={flip} busy={busy} />}>
      <p className="text-sm text-ink-dim">
        {on
          ? "On: only models priced $0 are used. Paid models, and models with no price, are skipped."
          : "Off: paid models may be used, within the budgets below. A model with no price counts as paid."}
      </p>
      {error && <p role="alert" className="mt-2 text-sm text-bad">{error}</p>}
    </Card>
  );
}

function BudgetRow({ b, done }: { b: BudgetLine; done: (m: string) => void }) {
  const [tone, word, colour] = STATE[b.state];
  return (
    <tr className="align-middle">
      <td className="px-2 py-2">{SCOPE_NAME[b.scope]}</td>
      <td className="px-2 py-2">{b.name}</td>
      <td className="w-56 px-2 py-2">
        <Progress value={b.pct} tone={colour} />
        <p className="mt-1 text-xs text-ink-dim">
          {money(b.spent_usd)} of {money(b.limit_usd)} ({b.pct}%){b.eval_usd > 0 && `, evals ${money(b.eval_usd)}`}
        </p>
      </td>
      <td className="px-2 py-2">{b.alert_pct}%</td>
      <td className="px-2 py-2"><Badge tone={tone}>{word}</Badge></td>
      <td className="px-2 py-2">
        <Action label="Remove" confirm={`Remove the ${b.name} budget?`} done={done}
          run={() => change("DELETE", `/api/ai/budgets/${b.id}`)} />
      </td>
    </tr>
  );
}

function AddBudget({ data, done }: { data: AiBudgets; done: (m: string) => void }) {
  const [scope, setScope] = useState<BudgetScope>("provider");
  const [key, setKey] = useState("");
  const [limit, setLimit] = useState("");
  const [alert, setAlert] = useState("80");
  const choices = data.choices[scope] ?? [];
  return (
    <Card icon={ICON.plus} accent="#00BFFF" title="Add or change a budget">
      <Form
        label="Save budget"
        submit={() => change("POST", "/api/ai/budgets", { scope, key, limit_usd: limit, alert_pct: alert })}
        reset={() => setLimit("")}
        onDone={done}
      >
        <select className={FIELD} aria-label="Scope" value={scope}
          onChange={(e) => { setScope(e.target.value as BudgetScope); setKey(""); }}>
          {SCOPES.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
        {scope !== "global" && (
          <select className={FIELD} aria-label="Applies to" value={key} onChange={(e) => setKey(e.target.value)}>
            <option value="">Choose...</option>
            {choices.map((c) => (
              <option key={c.key} value={c.key}>{c.name}{c.pricing ? ` (${c.pricing})` : ""}</option>
            ))}
          </select>
        )}
        <input className={`${FIELD} w-32`} aria-label="Monthly limit in USD" placeholder="USD a month"
          inputMode="decimal" value={limit} onChange={(e) => setLimit(e.target.value)} />
        <input className={`${FIELD} w-24`} aria-label="Alert at percent" placeholder="alert %"
          inputMode="numeric" value={alert} onChange={(e) => setAlert(e.target.value)} />
      </Form>
      <p className="mt-2 text-xs text-ink-dim">
        Saving the same scope again changes its limit. At the alert line you get one message a month, and one more when the limit is reached; then its paid models are skipped and the next free model answers. Nothing is ever bought or upgraded.
      </p>
    </Card>
  );
}

function SpendList({ title, lines }: { title: string; lines: SpendLine[] }) {
  return (
    <div>
      <p className="label mb-1">{title}</p>
      {lines.length ? (
        <ul className="space-y-0.5 text-sm">
          {lines.map((l) => (
            <li key={l.key} className="flex justify-between gap-3">
              <span className="truncate">{l.key}</span>
              <span>{money(l.spent_usd)}{l.eval_usd > 0 && <span className="text-ink-dim"> (evals {money(l.eval_usd)})</span>}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-ink-dim">Nothing paid yet.</p>
      )}
    </div>
  );
}

/** Monthly money limits per scope, the month's spend, and the free-only switch. */
export function Budgets({ done }: { done: (message: string) => void }) {
  const budgets = useResource<AiBudgets>("/api/ai/budgets", null, 60_000);
  const data = budgets.data;
  const changed = (message: string) => {
    done(message);
    budgets.reload();
  };
  if (budgets.error && !data) {
    return <Card title="Budgets unavailable"><Empty>See the service log. {budgets.error}</Empty></Card>;
  }
  if (!data) return <p className="text-sm text-ink-dim">Loading...</p>;
  if (!data.available) {
    return <Card title="Budgets are not set up"><Empty>Restart the service to turn budgets on.</Empty></Card>;
  }
  const spend = data.spend;
  return (
    <div className="space-y-4">
      <FreeOnly on={data.free_only} done={changed} />
      <Card icon={ICON.bars} accent="#FFB547" title={`Monthly budgets${data.month ? ` · ${data.month}` : ""}`}>
        {data.budgets.length ? (
          <Table heads={["Scope", "Applies to", "Spent this month", "Alert at", "State", ""]}>
            {data.budgets.map((b) => <BudgetRow key={b.id} b={b} done={changed} />)}
          </Table>
        ) : (
          <Empty>No budgets yet. Free models are never limited; add one before giving a paid provider credits.</Empty>
        )}
      </Card>
      <AddBudget data={data} done={changed} />
      {spend && (
        <Card icon={ICON.clock} accent="#895CFF" title="This month so far">
          <p className="mb-3 text-sm text-ink-dim">
            {money(spend.spent_usd)} spent{spend.eval_usd > 0 ? `, of which evaluations ${money(spend.eval_usd)}` : ""}. Free and unpriced models count as $0.
          </p>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <SpendList title="By provider" lines={spend.by_provider} />
            <SpendList title="By model" lines={spend.by_model} />
            <SpendList title="By employee" lines={spend.by_member} />
            <SpendList title="By workspace" lines={spend.by_workspace} />
          </div>
        </Card>
      )}
    </div>
  );
}

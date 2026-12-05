import { useState } from "react";
import { Action } from "../../components/Action";
import { Form } from "../../components/Form";
import { BUTTON, FIELD, Table } from "../../components/kit";
import { Badge, Card, Empty, Kpi } from "../../components/ui";
import { change } from "../../lib/api";
import { inZone } from "../../lib/alarms";
import { useResource } from "../../lib/resource";
import type { MoneyDoc, MoneyRecord } from "../../lib/reports";
import { useZone } from "../../lib/zone";

type Options = MoneyDoc["options"];

function Pick({ label, value, onChange, options }: {
  label: string; value: string; onChange: (value: string) => void; options: string[];
}) {
  return (
    <label className="flex items-center gap-2 text-xs text-ink-dim">
      {label}
      <select className={FIELD} value={value} onChange={(e) => onChange(e.target.value)} aria-label={label}>
        {options.map((o) => <option key={o} value={o}>{o || "none"}</option>)}
      </select>
    </label>
  );
}

const AMOUNT_OF = (r?: MoneyRecord) => (r ? String(r.amount_inr) : "");

/** Adds an earning, or edits the one it is given. Defaults are the server's own first choices. */
function EarningForm({ options, zone, existing, done, cancel }: {
  options: Options; zone: string; existing?: MoneyRecord; done: (message: string) => void; cancel?: () => void;
}) {
  const [amount, setAmount] = useState(AMOUNT_OF(existing));
  const [stream, setStream] = useState(existing?.stream ?? options.streams[0] ?? "");
  const [certainty, setCertainty] = useState(existing?.certainty ?? options.certainties[0] ?? "");
  const [probability, setProbability] = useState(String(existing?.probability ?? 0.5));
  const [on, setOn] = useState(existing?.occurred_on ?? inZone(zone).date);
  const [note, setNote] = useState(existing?.note ?? "");
  const certain = certainty === "actual";
  return (
    <Form
      label={existing ? "Save earning" : "Add earning"}
      reset={() => { if (!existing) { setAmount(""); setNote(""); } }}
      submit={() => change("POST", existing ? `/api/reports/money/earning/${encodeURIComponent(existing.id)}` : "/api/reports/money/earning", {
        amount, stream, certainty, occurred_on: on, note, ...(certain ? {} : { probability }),
      })}
      onDone={done}
    >
      <input className={`${FIELD} w-32`} inputMode="decimal" placeholder="Amount (Rs)" aria-label="Earning amount in rupees" value={amount} onChange={(e) => setAmount(e.target.value)} />
      <Pick label="Stream" value={stream} onChange={setStream} options={options.streams} />
      <Pick label="Certainty" value={certainty} onChange={setCertainty} options={options.certainties} />
      {!certain && (
        <input className={`${FIELD} w-24`} inputMode="decimal" aria-label="Probability from 0 to 1" placeholder="0 to 1" value={probability} onChange={(e) => setProbability(e.target.value)} />
      )}
      <input className={FIELD} type="date" aria-label="Date of the earning" value={on} onChange={(e) => setOn(e.target.value)} />
      <input className={`${FIELD} min-w-[10rem] flex-1`} placeholder="Note (optional)" aria-label="Earning note" value={note} onChange={(e) => setNote(e.target.value)} />
      {cancel && <button type="button" className={BUTTON} onClick={cancel}>Cancel</button>}
    </Form>
  );
}

function ExpenseForm({ options, zone, existing, done, cancel }: {
  options: Options; zone: string; existing?: MoneyRecord; done: (message: string) => void; cancel?: () => void;
}) {
  const [amount, setAmount] = useState(AMOUNT_OF(existing));
  const [category, setCategory] = useState(existing?.category ?? options.categories[0] ?? "");
  const [recurrence, setRecurrence] = useState(existing?.recurrence ?? options.recurrences[0] ?? "");
  const [project, setProject] = useState(existing?.project ?? "");
  const [on, setOn] = useState(existing?.occurred_on ?? inZone(zone).date);
  const [note, setNote] = useState(existing?.note ?? "");
  return (
    <Form
      label={existing ? "Save expense" : "Add expense"}
      reset={() => { if (!existing) { setAmount(""); setNote(""); } }}
      submit={() => change("POST", existing ? `/api/reports/money/expense/${encodeURIComponent(existing.id)}` : "/api/reports/money/expense", {
        amount, category, recurrence, project_key: project, occurred_on: on, note,
      })}
      onDone={done}
    >
      <input className={`${FIELD} w-32`} inputMode="decimal" placeholder="Amount (Rs)" aria-label="Expense amount in rupees" value={amount} onChange={(e) => setAmount(e.target.value)} />
      <Pick label="Category" value={category} onChange={setCategory} options={options.categories} />
      <Pick label="Repeats" value={recurrence} onChange={setRecurrence} options={options.recurrences} />
      <Pick label="Project" value={project} onChange={setProject} options={["", ...options.projects]} />
      <input className={FIELD} type="date" aria-label="Date of the expense" value={on} onChange={(e) => setOn(e.target.value)} />
      <input className={`${FIELD} min-w-[10rem] flex-1`} placeholder="Note (optional)" aria-label="Expense note" value={note} onChange={(e) => setNote(e.target.value)} />
      {cancel && <button type="button" className={BUTTON} onClick={cancel}>Cancel</button>}
    </Form>
  );
}

function Records({ title, rows, kind, onEdit, done }: {
  title: string; rows: MoneyRecord[]; kind: "earning" | "expense"; onEdit: (record: MoneyRecord) => void; done: (message: string) => void;
}) {
  return (
    <Card title={title} aside={<span className="text-xs text-ink-dim">newest 25</span>}>
      {rows.length ? (
        <Table heads={["Date", "Amount", kind === "earning" ? "Stream" : "Category", "Note", ""]}>
          {rows.map((r) => (
            <tr key={r.id}>
              <td className="whitespace-nowrap px-2 py-2">{r.occurred_on}</td>
              <td className="whitespace-nowrap px-2 py-2">{r.amount}</td>
              <td className="px-2 py-2">
                {kind === "earning" ? r.stream : r.category}
                {kind === "earning" && r.certainty !== "actual" && <Badge tone="warn">{r.certainty} · {r.probability}</Badge>}
                {kind === "expense" && r.recurrence !== "one-off" && <Badge tone="cyan">{r.recurrence}</Badge>}
              </td>
              <td className="px-2 py-2 text-ink-dim">{r.note || (r.project ? r.project : "-")}</td>
              <td className="px-2 py-2">
                <span className="flex gap-1.5">
                  <button className={BUTTON} onClick={() => onEdit(r)} aria-label={`Edit ${kind} of ${r.amount} on ${r.occurred_on}`}>Edit</button>
                  <Action
                    label="Delete"
                    confirm={`Delete this ${kind} of ${r.amount}?`}
                    run={() => change("DELETE", `/api/reports/money/${kind}/${encodeURIComponent(r.id)}`)}
                    done={done}
                  />
                </span>
              </td>
            </tr>
          ))}
        </Table>
      ) : (
        <Empty>{kind === "earning" ? "No earning recorded yet." : "No expense recorded yet."}</Empty>
      )}
    </Card>
  );
}

/** The revenue and expense ledger: the position, what was added, and the forms to add, edit or delete. */
export function Money() {
  const { data, error, loading, reload } = useResource<MoneyDoc>("/api/reports/money");
  const zone = useZone();
  const [note, setNote] = useState("");
  const [editing, setEditing] = useState<{ kind: "earning" | "expense"; record: MoneyRecord } | null>(null);
  if (!data) {
    return <Card title="Money"><Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty></Card>;
  }
  const done = (message: string) => {
    setNote(message);
    setEditing(null);
    reload();
  };
  const p = data.position;
  return (
    <div className="space-y-4">
      {note && <p role="status" className="glass px-4 py-2 text-sm text-ok">{note}</p>}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <Kpi label="Gross" value={p.gross} tone="#20D98A" hint="money that has arrived" />
        <Kpi label="Spent" value={p.spent} tone="#FFB547" />
        <Kpi label="Net" value={p.net} tone={p.loss_making ? "#FF4D5E" : "#00BFFF"} hint={p.loss_making ? "losing money" : undefined} />
        <Kpi label="Monthly burn" value={p.burn} tone="#895CFF" hint="recurring costs" />
        <Kpi label="Pipeline" value={p.pipeline} tone="#94A8BA" hint={`weighted, not counted above${p.slipped ? ` · ${p.slipped} slipped` : ""}`} />
      </div>
      {data.warnings.map((w, i) => <p key={i} className="glass px-4 py-2 text-sm text-warn">{w}</p>)}
      <Card title={editing ? `Edit ${editing.kind}` : "Record money"}>
        {editing ? (
          editing.kind === "earning" ? (
            <EarningForm key={editing.record.id} options={data.options} zone={zone} existing={editing.record} done={done} cancel={() => setEditing(null)} />
          ) : (
            <ExpenseForm key={editing.record.id} options={data.options} zone={zone} existing={editing.record} done={done} cancel={() => setEditing(null)} />
          )
        ) : (
          <div className="space-y-4">
            <EarningForm options={data.options} zone={zone} done={done} />
            <ExpenseForm options={data.options} zone={zone} done={done} />
          </div>
        )}
      </Card>
      <Card title="By project">
        {data.projects.length ? (
          <Table heads={["Project", "Gross", "Spent", "Net"]}>
            {data.projects.map((r) => (
              <tr key={r.key}>
                <td className="px-2 py-2">{r.key}</td>
                <td className="px-2 py-2">{r.gross}</td>
                <td className="px-2 py-2">{r.spent}</td>
                <td className="px-2 py-2">{r.net}</td>
              </tr>
            ))}
          </Table>
        ) : (
          <Empty>Nothing recorded yet. Add an earning or an expense above.</Empty>
        )}
      </Card>
      <div className="grid gap-4 xl:grid-cols-2">
        <Records title="Earnings" rows={data.earnings} kind="earning" onEdit={(record) => setEditing({ kind: "earning", record })} done={done} />
        <Records title="Expenses" rows={data.expenses} kind="expense" onEdit={(record) => setEditing({ kind: "expense", record })} done={done} />
      </div>
    </div>
  );
}

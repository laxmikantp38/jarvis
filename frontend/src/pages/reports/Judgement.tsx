import { useState } from "react";
import { Form } from "../../components/Form";
import { BUTTON, FIELD, Table } from "../../components/kit";
import { Badge, Card, Empty } from "../../components/ui";
import { change } from "../../lib/api";
import { useResource } from "../../lib/resource";
import type { DecisionRow, ExperimentRow, ReviewDoc } from "../../lib/reports";

const Loading = ({ title, error, loading }: { title: string; error: string; loading: boolean }) => (
  <Card title={title}><Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty></Card>
);

const Said = ({ text }: { text: string }) =>
  text ? <p role="status" className="glass px-4 py-2 text-sm text-ok">{text}</p> : null;

function Invalidate({ id, done }: { id: string; done: (message: string) => void }) {
  const [note, setNote] = useState("");
  return (
    <Form
      label="Mark"
      className="mt-2"
      submit={() => change("POST", `/api/reports/decisions/${encodeURIComponent(id)}/invalidate`, { note })}
      onDone={done}
    >
      <input className={`${FIELD} min-w-[14rem] flex-1`} placeholder="Why it no longer holds" aria-label="Why it no longer holds" value={note} onChange={(e) => setNote(e.target.value)} />
    </Form>
  );
}

function DecisionLine({ d, done }: { d: DecisionRow; done: (message: string) => void }) {
  const [asking, setAsking] = useState(false);
  return (
    <li className="py-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <p className="font-semibold">{d.statement}</p>
        <Badge tone={d.still_holds ? "ok" : "warn"}>{d.still_holds ? "still holds" : d.status}</Badge>
      </div>
      <p className="mt-1 text-sm text-ink-dim">Because {d.reasoning}</p>
      <p className="mt-1 text-xs text-ink-dim">
        {d.decided_on} · {d.revisit}
        {d.note ? ` · ${d.note}` : ""}
      </p>
      {d.still_holds && (
        <>
          <button className={`${BUTTON} mt-2`} aria-expanded={asking} onClick={() => setAsking(!asking)}>No longer holds</button>
          {asking && <Invalidate id={d.id} done={(m) => { setAsking(false); done(m); }} />}
        </>
      )}
    </li>
  );
}

export function Decisions() {
  const { data, error, loading, reload } = useResource<{ decisions: DecisionRow[] }>("/api/reports/decisions");
  const [statement, setStatement] = useState("");
  const [reasoning, setReasoning] = useState("");
  const [revisit, setRevisit] = useState("");
  const [note, setNote] = useState("");
  if (!data) return <Loading title="Decisions" error={error} loading={loading} />;
  const done = (message: string) => { setNote(message); reload(); };
  return (
    <div className="space-y-4">
      <Said text={note} />
      <Card title="Record a decision">
        <Form
          label="Record"
          reset={() => { setStatement(""); setReasoning(""); setRevisit(""); }}
          submit={() => change("POST", "/api/reports/decisions", { statement, reasoning, revisit_on: revisit })}
          onDone={done}
        >
          <input className={`${FIELD} min-w-[14rem] flex-1`} placeholder="What was decided" aria-label="What was decided" value={statement} onChange={(e) => setStatement(e.target.value)} />
          <input className={`${FIELD} min-w-[14rem] flex-1`} placeholder="Because" aria-label="The reasoning" value={reasoning} onChange={(e) => setReasoning(e.target.value)} />
          <label className="flex items-center gap-2 text-xs text-ink-dim">
            Revisit on
            <input className={FIELD} type="date" aria-label="Revisit on" value={revisit} onChange={(e) => setRevisit(e.target.value)} />
          </label>
        </Form>
        <p className="mt-2 text-xs text-ink-dim">The reasoning is required: it is the only part that is any use in six months.</p>
      </Card>
      <Card title="Decisions">
        {data.decisions.length ? (
          <ul className="divide-y divide-white/5">
            {data.decisions.map((d) => <DecisionLine key={d.id} d={d} done={done} />)}
          </ul>
        ) : (
          <Empty>Nothing recorded yet. Record what was chosen and why.</Empty>
        )}
      </Card>
    </div>
  );
}

function Conclude({ id, done }: { id: string; done: (message: string) => void }) {
  const [result, setResult] = useState("");
  const [learned, setLearned] = useState("");
  return (
    <Form
      label="Conclude"
      className="mt-2"
      submit={() => change("POST", `/api/reports/experiments/${encodeURIComponent(id)}/conclude`, { result, learned })}
      onDone={done}
    >
      <input className={`${FIELD} w-32`} inputMode="decimal" placeholder="Result" aria-label="The number it reached" value={result} onChange={(e) => setResult(e.target.value)} />
      <input className={`${FIELD} min-w-[14rem] flex-1`} placeholder="What it taught" aria-label="What it taught" value={learned} onChange={(e) => setLearned(e.target.value)} />
    </Form>
  );
}

const PHASE_TONE: Record<string, string> = { running: "cyan", "due a verdict": "warn", concluded: "ok" };

export function Experiments() {
  const { data, error, loading, reload } = useResource<{ experiments: ExperimentRow[] }>("/api/reports/experiments");
  const [form, setForm] = useState({ hypothesis: "", metric: "", baseline: "", target: "", days: "14" });
  const [note, setNote] = useState("");
  const [open, setOpen] = useState("");
  if (!data) return <Loading title="Experiments" error={error} loading={loading} />;
  const done = (message: string) => { setNote(message); setOpen(""); reload(); };
  const set = (name: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [name]: e.target.value });
  return (
    <div className="space-y-4">
      <Said text={note} />
      <Card title="Start an experiment">
        <Form
          label="Start"
          reset={() => setForm({ hypothesis: "", metric: "", baseline: "", target: "", days: "14" })}
          submit={() => change("POST", "/api/reports/experiments", form)}
          onDone={done}
        >
          <input className={`${FIELD} min-w-[14rem] flex-1`} placeholder="What you are testing" aria-label="What you are testing" value={form.hypothesis} onChange={set("hypothesis")} />
          <input className={`${FIELD} w-28`} placeholder="Metric" aria-label="Metric" value={form.metric} onChange={set("metric")} />
          <input className={`${FIELD} w-24`} inputMode="decimal" placeholder="From" aria-label="Starting number" value={form.baseline} onChange={set("baseline")} />
          <input className={`${FIELD} w-24`} inputMode="decimal" placeholder="To" aria-label="Target number" value={form.target} onChange={set("target")} />
          <input className={`${FIELD} w-20`} inputMode="numeric" placeholder="Days" aria-label="Days to run" value={form.days} onChange={set("days")} />
        </Form>
        <p className="mt-2 text-xs text-ink-dim">The starting number cannot be filled in afterwards. Inconclusive is an allowed answer.</p>
      </Card>
      <Card title="Experiments">
        {data.experiments.length ? (
          <Table heads={["Hypothesis", "Metric", "From", "To", "Reached", "Phase", "Learned"]}>
            {data.experiments.map((e) => (
              <tr key={e.id} className="align-top">
                <td className="px-2 py-2">
                  <p>{e.hypothesis}</p>
                  <p className="text-xs text-ink-dim">{e.started_on} to {e.ends_on}</p>
                  {!e.conclusion && (
                    <>
                      <button className={`${BUTTON} mt-1`} aria-expanded={open === e.id} onClick={() => setOpen(open === e.id ? "" : e.id)}>Conclude</button>
                      {open === e.id && <Conclude id={e.id} done={done} />}
                    </>
                  )}
                </td>
                <td className="px-2 py-2">{e.metric}</td>
                <td className="px-2 py-2">{e.baseline}</td>
                <td className="px-2 py-2">{e.target}</td>
                <td className="px-2 py-2">{e.result || "-"}</td>
                <td className="px-2 py-2"><Badge tone={PHASE_TONE[e.phase] ?? "dim"}>{e.conclusion || e.phase}</Badge></td>
                <td className="px-2 py-2 text-ink-dim">{e.learned || "-"}</td>
              </tr>
            ))}
          </Table>
        ) : (
          <Empty>Nothing running. An experiment needs a number before it starts.</Empty>
        )}
      </Card>
    </div>
  );
}

export function Review() {
  const { data, error, loading } = useResource<ReviewDoc>("/api/reports/review");
  if (!data) return <Loading title="Weekly review" error={error} loading={loading} />;
  return (
    <div className="space-y-4">
      <Card title="Three things for next week" aside={<span className="text-xs text-ink-dim">week of {data.week_of}</span>}>
        {data.focus.length ? (
          <ol className="space-y-2 text-sm">
            {data.focus.map((f, i) => (
              <li key={i} className="flex gap-3"><span className="font-display font-extrabold text-cyan">{i + 1}</span><span>{f}</span></li>
            ))}
          </ol>
        ) : (
          <Empty>Not enough yet. A week of real use and this will have an opinion.</Empty>
        )}
      </Card>
      <div className="grid gap-4 xl:grid-cols-2">
        {data.sections.map((s, i) => (
          <Card key={`${i}-${s.heading}`} title={s.heading}>
            {s.lines.length ? (
              <ul className="space-y-1 text-sm">{s.lines.map((l, i) => <li key={i}>{l}</li>)}</ul>
            ) : (
              <Empty>{s.unknown || "Nothing recorded."}</Empty>
            )}
          </Card>
        ))}
      </div>
    </div>
  );
}

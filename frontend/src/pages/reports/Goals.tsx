import { useState } from "react";
import { Form } from "../../components/Form";
import { FIELD, BUTTON } from "../../components/kit";
import { Badge, Card, Empty, Progress } from "../../components/ui";
import { change } from "../../lib/api";
import { useResource } from "../../lib/resource";
import { VERDICT_TONE, goalTree, verdictWord } from "../../lib/reports";
import type { GoalRow, GoalsDoc } from "../../lib/reports";

function TargetForm({ goal, done }: { goal: GoalRow; done: (message: string) => void }) {
  const [value, setValue] = useState(goal.target_input === null ? "" : String(goal.target_input));
  const money = goal.type === "monetary";
  return (
    <Form
      label="Save"
      className="mt-2"
      submit={() => change("POST", `/api/reports/goals/${encodeURIComponent(goal.key)}/target`, { target: value })}
      onDone={done}
    >
      <label className="flex items-center gap-2 text-xs text-ink-dim">
        {money ? "Target in rupees" : `Target${goal.unit ? ` (${goal.unit})` : ""}`}
        <input
          className={`${FIELD} w-36`}
          inputMode="decimal"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          aria-label={`Target for ${goal.name}`}
        />
      </label>
    </Form>
  );
}

function GoalLine({ goal, depth, editing, onEdit, done }: {
  goal: GoalRow; depth: number; editing: boolean; onEdit: () => void; done: (message: string) => void;
}) {
  return (
    <li className="py-3" style={{ paddingLeft: `${depth * 1.25}rem` }}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-semibold">{goal.name}</p>
        <span className="flex items-center gap-2">
          <Badge tone={VERDICT_TONE[goal.verdict] ?? "dim"}>{verdictWord(goal.verdict)}</Badge>
          <button className={BUTTON} onClick={onEdit} aria-expanded={editing}>
            {goal.allocated ? "Change target" : "Set target"}
          </button>
        </span>
      </div>
      <p className="mt-1 text-sm text-ink-dim">
        {goal.allocated ? `${goal.current} of ${goal.target}` : `${goal.current} so far · no target set yet`}
        {" · "}
        {goal.days_left} days left
      </p>
      {goal.progress !== null && (
        <div className="mt-2 max-w-md">
          <Progress value={goal.progress} />
        </div>
      )}
      {goal.pace ? (
        <p className="mt-1 text-xs text-ink-dim">
          Needs {goal.pace.needed_per_month} a month, running at {goal.pace.running_per_month}
          {goal.pace.projected ? `, projected ${goal.pace.projected}` : ""}
          {goal.pace.gap ? ` (gap ${goal.pace.gap})` : ""}
        </p>
      ) : (
        goal.limiting_factor && <p className="mt-1 text-xs text-ink-dim">{goal.limiting_factor}</p>
      )}
      {editing && <TargetForm goal={goal} done={done} />}
    </li>
  );
}

/** The goal tree with its pace, and a target a person can set where none exists yet. */
export function Goals() {
  const { data, error, loading, reload } = useResource<GoalsDoc>("/api/reports/goals");
  const [editing, setEditing] = useState("");
  const [note, setNote] = useState("");
  if (!data) {
    return <Card title="Goals"><Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty></Card>;
  }
  if (!data.goals.length) {
    return <Card title="Goals"><Empty>No goal is configured. Set one in config.toml under [goals].</Empty></Card>;
  }
  const done = (message: string) => {
    setNote(message);
    setEditing("");
    reload();
  };
  return (
    <div className="space-y-4">
      {note && <p role="status" className="glass px-4 py-2 text-sm text-ok">{note}</p>}
      <Card title="Goal tree" aside={<span className="text-xs text-ink-dim">computed from money that has arrived</span>}>
        <ul className="divide-y divide-white/5">
          {goalTree(data.goals).map(({ goal, depth }) => (
            <GoalLine
              key={goal.key}
              goal={goal}
              depth={depth}
              editing={editing === goal.key}
              onEdit={() => setEditing(editing === goal.key ? "" : goal.key)}
              done={done}
            />
          ))}
        </ul>
      </Card>
      {data.explanation && (
        <Card title="What would have to change">
          <p className="text-sm text-ink-dim">{data.explanation}</p>
        </Card>
      )}
    </div>
  );
}

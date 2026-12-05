import { useState } from "react";
import { Form } from "../../components/Form";
import { FIELD } from "../../components/kit";
import { Card } from "../../components/ui";
import { change } from "../../lib/api";
import { withZone } from "../../lib/deadline";
import { useZone } from "../../lib/zone";
import type { Board } from "../../lib/workTypes";

export interface Prefill {
  member?: string;
  project?: string;
}

const PRIORITIES = ["low", "normal", "high", "urgent"];

/** The server owns the rules (who works where, valid deadline, unknown dependency); its refusal shows under the form. */
export function NewTask({ board, prefill, onDone, onClose }: {
  board: Board; prefill: Prefill; onDone: (message: string) => void; onClose: () => void;
}) {
  const zone = useZone();
  const [title, setTitle] = useState("");
  const [brief, setBrief] = useState("");
  const [member, setMember] = useState(prefill.member ?? "");
  const [project, setProject] = useState(prefill.project ?? (board.project === "all" ? "" : board.project));
  const [priority, setPriority] = useState("normal");
  const [deadline, setDeadline] = useState("");
  const [depends, setDepends] = useState("");
  const [output, setOutput] = useState("");
  const openJobs = board.jobs.filter((j) => j.open);

  const field = (label: string, control: React.ReactNode, wide = false) => (
    <label className={`flex flex-col gap-1 text-xs text-ink-dim ${wide ? "sm:col-span-2" : ""}`}>
      {label}
      {control}
    </label>
  );

  return (
    <Card title="New task" aside={<button type="button" className="text-xs text-ink-dim hover:text-ink" onClick={onClose}>Close</button>}>
      <Form
        label="Create task"
        className="space-y-2"
        submit={() =>
          change("POST", "/api/tasks", {
            title, brief, member, project, priority, deadline: withZone(deadline, zone), depends_on: depends, expected_output: output,
          })
        }
        reset={() => {
          setTitle(""); setBrief(""); setDeadline(""); setDepends(""); setOutput("");
        }}
        onDone={onDone}
      >
        <div className="grid w-full gap-3 sm:grid-cols-2">
          {field("Title", <input className={FIELD} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} placeholder="What needs doing" />)}
          {field(
            "Assign to",
            <select className={FIELD} value={member} onChange={(e) => setMember(e.target.value)}>
              <option value="">Choose an employee</option>
              {board.members.map((m) => <option key={m.key} value={m.key}>{m.name} · {m.title}</option>)}
            </select>,
          )}
          {field("Brief", <textarea className={`${FIELD} min-h-[4.5rem]`} value={brief} onChange={(e) => setBrief(e.target.value)} placeholder="The details they need" />, true)}
          {field(
            "Workspace",
            <select className={FIELD} value={project} onChange={(e) => setProject(e.target.value)}>
              <option value="">No workspace</option>
              {board.projects.map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}
            </select>,
          )}
          {field(
            "Priority",
            <select className={FIELD} value={priority} onChange={(e) => setPriority(e.target.value)}>
              {PRIORITIES.map((p) => <option key={p} value={p}>{p}</option>)}
            </select>,
          )}
          {field("Deadline", <input className={FIELD} type="datetime-local" value={deadline} onChange={(e) => setDeadline(e.target.value)} />)}
          {field(
            "Depends on (task ids)",
            <>
              <input className={FIELD} list="open-task-ids" value={depends} onChange={(e) => setDepends(e.target.value)} placeholder="optional, comma separated" />
              <datalist id="open-task-ids">
                {openJobs.map((j) => <option key={j.id} value={j.id}>{j.title}</option>)}
              </datalist>
            </>,
          )}
          {field("Expected output", <input className={FIELD} value={output} onChange={(e) => setOutput(e.target.value)} placeholder="What done looks like" />, true)}
        </div>
      </Form>
    </Card>
  );
}

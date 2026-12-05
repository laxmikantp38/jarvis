import { useState } from "react";
import { Action } from "../../components/Action";
import { Form } from "../../components/Form";
import { FIELD, Table } from "../../components/kit";
import { Badge, Card, Empty } from "../../components/ui";
import { change } from "../../lib/api";
import type { WorkspaceDoc } from "../../lib/workspaceTypes";

const KINDS = ["fact", "decision", "note", "preference", "brand", "product", "technical", "task", "worked", "failed"];
const MAX_TEXT = 1000;
export const MEMORY_PAGE = 100;

export function Memory({ doc, done, offset, setOffset }: {
  doc: WorkspaceDoc; done: (message: string) => void; offset: number; setOffset: (n: number) => void;
}) {
  const [kind, setKind] = useState("note");
  const [text, setText] = useState("");
  const base = `/api/workspaces/${encodeURIComponent(doc.project.key)}/memory`;
  const shown = doc.memory_offset + doc.memory.length;
  return (
    <div className="space-y-4">
      <Card accent="#00BFFF" title={`Remember something about ${doc.project.name}`}>
        <Form submit={() => change("POST", base, { kind, text })} onDone={done} label="Remember" reset={() => setText("")}>
          <select aria-label="Kind" value={kind} onChange={(e) => setKind(e.target.value)} className={FIELD}>
            {KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
          </select>
          <input
            aria-label="Memory text" value={text} maxLength={MAX_TEXT} onChange={(e) => setText(e.target.value)}
            placeholder="something the team should remember" className={`${FIELD} min-w-[16rem] flex-1`}
          />
        </Form>
      </Card>
      <Card accent="#00BFFF" title={`Memory (${doc.memory_total})`}>
        {doc.memory.length === 0 ? (
          <Empty>Nothing remembered yet. Agents and you can add entries here; they stay in this workspace.</Empty>
        ) : (
          <Table heads={["Kind", "Entry", "By", "Added", ""]}>
            {doc.memory.map((e) => (
              <tr key={e.id} className="align-top">
                <td className="px-2 py-2">{e.kind} {e.pinned && <Badge tone="cyan">pinned</Badge>}</td>
                <td className="px-2 py-2">{e.text}</td>
                <td className="px-2 py-2">{e.source}</td>
                <td className="px-2 py-2 whitespace-nowrap">{e.created_at.slice(0, 10)}</td>
                <td className="px-2 py-2">
                  <span className="flex gap-1.5">
                    <Action label={e.pinned ? "Unpin" : "Pin"} run={() => change("POST", `${base}/${e.id}/pin`, { pinned: !e.pinned })} done={done} />
                    <Action label="Delete" confirm="Delete this memory entry?" run={() => change("DELETE", `${base}/${e.id}`)} done={done} />
                  </span>
                </td>
              </tr>
            ))}
          </Table>
        )}
        {(offset > 0 || shown < doc.memory_total) && (
          <div className="mt-3 flex gap-4 text-sm">
            <button className="text-cyan underline disabled:opacity-40" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - MEMORY_PAGE))}>Newer</button>
            <button className="text-cyan underline disabled:opacity-40" disabled={shown >= doc.memory_total} onClick={() => setOffset(offset + MEMORY_PAGE)}>
              Older ({Math.max(0, doc.memory_total - shown)} more)
            </button>
          </div>
        )}
      </Card>
    </div>
  );
}

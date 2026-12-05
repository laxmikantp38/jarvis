import { Card, Empty, clock, describe } from "../../components/ui";
import type { WorkspaceDoc } from "../../lib/workspaceTypes";

export function Activity({ doc, zone }: { doc: WorkspaceDoc; zone: string }) {
  const events = [...doc.events].sort((a, b) => b.id - a.id);
  return (
    <Card accent="#00BFFF" title={`Activity in ${doc.project.name}`}>
      {events.length === 0 ? (
        <Empty>No events yet. Everything this workspace does is recorded here as it happens.</Empty>
      ) : (
        <ul className="scroll max-h-[32rem] space-y-2 overflow-y-auto pr-1">
          {events.map((e) => (
            <li key={e.id} className="flex gap-3 text-sm">
              <span className="w-12 shrink-0 text-ink-dim">{clock(e.at, zone)}</span>
              <span className="min-w-0">
                {e.member && <b className="font-semibold">{e.member} </b>}
                <span className="text-ink-dim">{describe(e.type, e.data)}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

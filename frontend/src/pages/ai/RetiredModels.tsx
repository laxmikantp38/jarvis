import { Action } from "../../components/Action";
import { Card } from "../../components/ui";
import { change } from "../../lib/api";
import type { AiRegistry } from "../../lib/types";

/** Models their provider no longer serves that are still on a list. Nothing changes until the owner confirms. */
export function RetiredModels({ reg, done }: { reg: AiRegistry; done: (message: string) => void }) {
  const listed = new Set([...reg.employees, ...reg.shared_lists].flatMap((list) => list.models));
  const gone = reg.models.filter((m) => m.retired && listed.has(m.ref));
  if (!gone.length) return null;
  return (
    <Card accent="#F59E0B" title="Retired by the provider">
      <ul className="space-y-2">
        {gone.map((m) => {
          const offer = m.replacement;
          return (
            <li key={m.ref} className="flex flex-wrap items-center gap-3 text-sm">
              <span>{m.label}: skipped, the next model on each list answers.</span>
              {offer ? (
                <Action
                  label={`Replace with ${offer.label}`}
                  confirm={`Replace ${m.label} with ${offer.label} on every model list that has it?`}
                  run={() => change("POST", "/api/ai/models/replace", { ref: m.ref, replacement: offer.ref })}
                  done={done}
                />
              ) : (
                <span className="text-ink-dim">No tested replacement is registered; add one and press Test.</span>
              )}
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

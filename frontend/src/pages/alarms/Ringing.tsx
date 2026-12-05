import { Action } from "../../components/Action";
import { change } from "../../lib/api";
import type { AlarmView } from "../../lib/alarms";

/** What is ringing now, with the three answers: snooze 10, snooze 30, or done. */
export function RingingList({ rows, snooze, done }: {
  rows: AlarmView[]; snooze: number[]; done: (message: string) => void;
}) {
  return (
    <ul className="space-y-2" aria-label="Alarms ringing now">
      {rows.map((a) => (
        <li key={a.key} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-bad/40 bg-bad/10 px-4 py-3">
          <div className="min-w-0">
            <p className="font-display text-base font-bold">{a.title}</p>
            <p className="text-xs text-ink-dim">Went off {a.last_local || "just now"}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            {snooze.map((m) => (
              <Action
                key={m}
                label={`Snooze ${m} min`}
                run={() => change("POST", `/api/alarms/${encodeURIComponent(a.key)}/snooze`, { minutes: m })}
                done={done}
              />
            ))}
            <Action
              label="Acknowledge"
              run={() => change("POST", `/api/alarms/${encodeURIComponent(a.key)}/acknowledge`)}
              done={done}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}

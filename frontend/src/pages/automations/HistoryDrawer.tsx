import { useEffect } from "react";
import { BUTTON } from "../../components/kit";
import { Badge, Empty } from "../../components/ui";
import { TRIGGER_LABEL } from "../../lib/automations";
import type { AutomationHistory, AutomationRun, AutomationView } from "../../lib/automations";
import { useResource } from "../../lib/resource";

function tone(run: AutomationRun): string {
  if (run.outcome === "running") return "cyan";
  if (run.outcome === "completed") return "ok";
  if (run.outcome.startsWith("skipped")) return "warn";
  return "bad";
}

/** One automation's runs, newest first, with each error in full. Closes on Escape. */
export function HistoryDrawer({ automation, close }: { automation: AutomationView; close: () => void }) {
  const url = `/api/automations/${encodeURIComponent(automation.id)}/history`;
  const { data, error, loading } = useResource<AutomationHistory>(url, automation.last_run?.id ?? null);
  useEffect(() => {
    const away = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    document.addEventListener("keydown", away);
    return () => document.removeEventListener("keydown", away);
  }, [close]);
  const runs = data?.runs ?? [];
  return (
    <>
      <div className="fixed inset-0 z-40 bg-black/50" onClick={close} aria-hidden />
      <aside role="dialog" aria-label={`History: ${automation.name}`}
        className="fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col border-l border-cyan/30 bg-[#061120]/95 shadow-[0_0_30px_rgba(0,191,255,0.2)] backdrop-blur">
        <div className="flex items-center justify-between gap-3 border-b border-white/10 px-5 py-4">
          <div className="min-w-0">
            <p className="truncate font-display text-lg font-bold">{automation.name}</p>
            <p className="text-xs text-ink-dim">{automation.describe} · {automation.member_name}</p>
          </div>
          <button type="button" className={BUTTON} onClick={close}>Close</button>
        </div>
        <div className="scroll min-h-0 flex-1 overflow-y-auto px-5 py-3">
          {error && <p role="alert" className="text-sm text-warn">Could not load: {error}</p>}
          {!data && loading && <p className="text-sm text-ink-dim">Loading...</p>}
          {data && !runs.length && <Empty>It has not run yet.</Empty>}
          <ol className="space-y-2">
            {runs.map((run) => (
              <li key={run.id} className="rounded-xl border border-white/10 bg-white/[0.03] px-3 py-2">
                <p className="flex flex-wrap items-center gap-2 text-sm">
                  <Badge tone={tone(run)}>{run.outcome_label}</Badge>
                  <span>{run.fired_local}</span>
                  <span className="text-xs text-ink-dim">{TRIGGER_LABEL[run.trigger] ?? run.trigger}</span>
                </p>
                {run.job_id && <p className="mt-1 text-xs text-ink-dim">Job {run.job_id}{run.finished_local ? `, ended ${run.finished_local}` : ""}</p>}
                {run.error && <p className="mt-1 whitespace-pre-wrap text-xs text-bad">{run.error}</p>}
              </li>
            ))}
          </ol>
        </div>
      </aside>
    </>
  );
}

import { useState } from "react";
import { change } from "../../lib/api";
import { useResource } from "../../lib/resource";
import { canReassign, verbsFor } from "../../lib/tasks";
import type { Verb } from "../../lib/tasks";
import type { BoardJob, TeamData } from "../../lib/workTypes";

export type Report = (note: { ok: boolean; text: string }) => void;

const WORD: Record<Verb, string> = { pause: "Pause", resume: "Resume", cancel: "Cancel", retry: "Retry" };
const SURE: Partial<Record<Verb, string>> = { cancel: "Cancel this task for good? Work below it is cancelled too." };

/**
 * Pause, resume, cancel, retry and reassign, through the team's own guarded endpoints. The team decides
 * what is allowed; a refusal comes back as a message and is shown, never swallowed.
 */
export function JobControls({ job, report, after, light = false }: { job: BoardJob; report: Report; after: () => void; light?: boolean }) {
  const [busy, setBusy] = useState("");
  const [picking, setPicking] = useState(false);
  const team = useResource<TeamData>(picking ? "/api/team" : null);
  const run = async (verb: Verb) => {
    const ask = SURE[verb];
    if (busy || (ask && !window.confirm(ask))) return;
    setBusy(verb);
    const result = await change("POST", `/api/jobs/${encodeURIComponent(job.id)}/${verb}`);
    setBusy("");
    report({ ok: result.ok, text: result.message });
    after();
  };
  const reassign = async (member: string) => {
    if (!member || busy) return;
    setBusy("reassign");
    const result = await change("POST", `/api/team/jobs/${encodeURIComponent(job.id)}/reassign`, { member });
    setBusy("");
    setPicking(false);
    report({ ok: result.ok, text: result.message });
    after();
  };
  const verbs = verbsFor(job);
  const movable = canReassign(job);
  if (!verbs.length && !movable) return null;
  const css = `rounded-md border px-2 py-0.5 text-[11px] font-semibold disabled:opacity-40 ${light ? "border-navy-700/30 bg-navy-900/5 text-navy-800 hover:bg-navy-900/10" : "border-white/15 bg-white/5 hover:bg-white/10"}`;
  const others = (team.data?.members ?? []).filter((m) => m.key !== job.member && m.enabled !== false);
  return (
    <span className="flex flex-wrap gap-1.5" onClick={(e) => e.stopPropagation()}>
      {verbs.map((verb) => (
        <button
          key={verb}
          type="button"
          disabled={Boolean(busy)}
          onClick={(e) => {
            e.stopPropagation();
            void run(verb);
          }}
          className={css}
        >
          {busy === verb ? "..." : WORD[verb]}
        </button>
      ))}
      {movable && !picking && (
        <button type="button" disabled={Boolean(busy)} className={css} onClick={(e) => { e.stopPropagation(); setPicking(true); }}>
          Reassign
        </button>
      )}
      {movable && picking && (
        <select
          aria-label={`Reassign ${job.title} to`}
          className={`${css} text-navy-950`}
          disabled={Boolean(busy) || !team.data}
          defaultValue=""
          onChange={(e) => void reassign(e.target.value)}
          onBlur={() => !busy && setPicking(false)}
        >
          <option value="" disabled>{team.data ? "Reassign to..." : "Loading..."}</option>
          {others.map((m) => <option key={m.key} value={m.key}>{m.name} ({m.title})</option>)}
        </select>
      )}
    </span>
  );
}

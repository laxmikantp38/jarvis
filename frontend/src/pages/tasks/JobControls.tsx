import { useState } from "react";
import { change } from "../../lib/api";
import { verbsFor } from "../../lib/tasks";
import type { Verb } from "../../lib/tasks";
import type { BoardJob } from "../../lib/workTypes";

export type Report = (note: { ok: boolean; text: string }) => void;

const WORD: Record<Verb, string> = { pause: "Pause", resume: "Resume", cancel: "Cancel", retry: "Retry" };
const SURE: Partial<Record<Verb, string>> = { cancel: "Cancel this task for good? Work below it is cancelled too." };

/**
 * Pause, resume, cancel and retry, through the team's own guarded endpoint. The team decides
 * what is allowed; a refusal comes back as a message and is shown, never swallowed.
 */
export function JobControls({ job, report, after, light = false }: { job: BoardJob; report: Report; after: () => void; light?: boolean }) {
  const [busy, setBusy] = useState("");
  const run = async (verb: Verb) => {
    const ask = SURE[verb];
    if (busy || (ask && !window.confirm(ask))) return;
    setBusy(verb);
    const result = await change("POST", `/api/jobs/${encodeURIComponent(job.id)}/${verb}`);
    setBusy("");
    report({ ok: result.ok, text: result.message });
    after();
  };
  const verbs = verbsFor(job);
  if (!verbs.length) return null;
  return (
    <span className="flex flex-wrap gap-1.5">
      {verbs.map((verb) => (
        <button
          key={verb}
          type="button"
          disabled={Boolean(busy)}
          onClick={(e) => {
            e.stopPropagation();
            void run(verb);
          }}
          className={`rounded-md border px-2 py-0.5 text-[11px] font-semibold disabled:opacity-40 ${light ? "border-navy-700/30 bg-navy-900/5 text-navy-800 hover:bg-navy-900/10" : "border-white/15 bg-white/5 hover:bg-white/10"}`}
        >
          {busy === verb ? "..." : WORD[verb]}
        </button>
      ))}
    </span>
  );
}

import { useState } from "react";
import { Action } from "../../components/Action";
import { BUTTON, FIELD } from "../../components/kit";
import { Badge } from "../../components/ui";
import { change } from "../../lib/api";
import type { Change } from "../../lib/api";

/** Marks anything that went through the test publisher: nothing was posted for real. */
export function TestBadge({ test }: { test: boolean }) {
  return test ? <Badge tone="warn">TEST</Badge> : <Badge tone="bad">LIVE</Badge>;
}

export const PUBLICATION_TONE: Record<string, string> = {
  pending: "cyan", in_flight: "warn", published: "ok", failed: "bad",
};
export const PUBLICATION_WORD: Record<string, string> = {
  pending: "scheduled", in_flight: "sending", published: "published", failed: "failed",
};

/** One metric: a number, or "not available" when the platform would not give it. Never 0 for missing. */
export function MetricValue({ name, value }: { name: string; value: number | null }) {
  const label = name.replace(/_/g, " ");
  if (value === null) {
    return <span className="text-ink-dim"><span>{label}</span> <i className="text-warn">not available</i></span>;
  }
  return <span>{label} <b>{value.toLocaleString("en-IN")}</b></span>;
}

/** A date-time picker that defaults to an hour from now, in the browser's own time. */
function soon(): string {
  const at = new Date(Date.now() + 60 * 60 * 1000);
  at.setMinutes(0, 0, 0);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())}T${pad(at.getHours())}:00`;
}

/** Pick a time, then run with it as an exact instant: used to schedule an approval and to move a scheduled post. */
export function TimePicker({ label, run, done }: {
  label: string; run: (at: string) => Promise<Change>; done: (message: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [at, setAt] = useState(soon);
  if (!open) return <button type="button" className={BUTTON} onClick={() => setOpen(true)}>{label}</button>;
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <input type="datetime-local" aria-label={`${label}: time`} className={FIELD} value={at} onChange={(e) => setAt(e.target.value)} />
      <Action label="Save" run={() => run(new Date(at).toISOString())} done={(m) => { setOpen(false); done(m); }} />
      <button type="button" className={BUTTON} onClick={() => setOpen(false)}>Cancel</button>
    </span>
  );
}

/** Move a scheduled post (and its other platforms of the same version) to a new time. */
export function Reschedule({ publication, done }: { publication: string; done: (message: string) => void }) {
  return (
    <TimePicker
      label="Reschedule"
      run={(at) => change("POST", `/api/social/publications/${encodeURIComponent(publication)}/reschedule`, { at })}
      done={done}
    />
  );
}

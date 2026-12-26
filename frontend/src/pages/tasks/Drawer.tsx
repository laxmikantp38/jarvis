import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { stamp } from "../../components/kit";
import { Person } from "../../components/Person";
import { Badge, Empty, Progress } from "../../components/ui";
import { useResource } from "../../lib/resource";
import { PRIORITY_TONE, STATUS_TONE, STATUS_WORD, dueText, progressOf, verificationWord } from "../../lib/tasks";
import type { TaskDetail } from "../../lib/workTypes";
import { WorkspaceBadge } from "./JobCard";
import { JobControls } from "./JobControls";
import type { Report } from "./JobControls";

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mt-5">
      <h3 className="label mb-2">{title}</h3>
      {children}
    </section>
  );
}

/** One task in full: its brief, log, dependencies, attempts and approvals. Escape closes it. */
export function Drawer({ id, zone, cue, close, pick, report, after }: {
  id: string; zone: string; cue: unknown; close: () => void; pick: (id: string) => void; report: Report; after: () => void;
}) {
  const { data: job, error, loading } = useResource<TaskDetail>(`/api/tasks/job/${encodeURIComponent(id)}`, cue);
  const panel = useRef<HTMLElement>(null);
  const opener = useRef<Element | null>(null);

  // Focus moves in when it opens, stays inside while it is open, and goes back to the card on close.
  useEffect(() => {
    opener.current = document.activeElement;
    panel.current?.focus();
    return () => {
      if (opener.current instanceof HTMLElement && opener.current.isConnected) opener.current.focus();
    };
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") return close();
      if (e.key !== "Tab" || !panel.current) return;
      const found = panel.current.querySelectorAll<HTMLElement>("a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex='-1'])");
      const first = found[0];
      const last = found[found.length - 1];
      const here = document.activeElement;
      if (!first || !last) {
        e.preventDefault();
      } else if (e.shiftKey && (here === first || here === panel.current)) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && here === last) {
        e.preventDefault();
        first.focus();
      } else if (!panel.current.contains(here)) {
        e.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [close]);
  const at = (iso: string) => stamp(iso, zone);
  return (
    <>
      <div className="fixed inset-0 z-40 bg-black/50" onClick={close} aria-hidden />
      <aside
        ref={panel}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-label="Task detail"
        className="scroll fixed inset-y-0 right-0 z-50 outline-none w-full max-w-xl overflow-y-auto border-l border-white/10 bg-navy-950 p-5 shadow-2xl"
      >
        <div className="flex items-start justify-between gap-3">
          <p className="label">Task {id}</p>
          <button className="rounded-lg border border-white/10 px-2.5 py-1 text-sm hover:bg-white/5" onClick={close} aria-label="Close task">Close</button>
        </div>
        {!job ? (
          <Empty>{loading ? "Loading..." : `${error || "Could not load."} It may have been removed.`}</Empty>
        ) : (
          <>
            <h2 className="mt-2 font-display text-xl font-extrabold">{job.title}</h2>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <Badge tone={STATUS_TONE[job.status]}>{STATUS_WORD[job.status] ?? job.status}</Badge>
              {verificationWord(job) && <Badge tone={job.verification === "verified" ? "ok" : job.verification === "failed_qa" ? "bad" : "dim"}>{verificationWord(job)}</Badge>}
              <Badge tone={PRIORITY_TONE[job.priority]}>{job.priority}</Badge>
              <WorkspaceBadge job={job} />
              {dueText(job, at) && <span className={`text-xs ${job.overdue ? "font-semibold text-bad" : "text-ink-dim"}`}>{dueText(job, at)}</span>}
            </div>
            <p className="mt-3 flex items-center gap-2 text-sm">
              <Person name={job.member_name} initials={job.initials} colour={job.colour} size="sm" />
              <Link className="hover:text-cyan" to={`/team/${job.member}`}>{job.member_name}</Link>
              {job.requested_by && (
                <span className="text-xs text-ink-dim">
                  asked by <Link className="hover:text-cyan" to={`/team/${job.requested_by}`}>{job.requested_by_name || job.requested_by}</Link>
                </span>
              )}
            </p>
            <div className="mt-3"><Progress value={progressOf(job)} /></div>
            <p className="mt-1 text-xs text-ink-dim">{job.steps} step{job.steps === 1 ? "" : "s"}{job.step_budget ? ` of ${job.step_budget} allowed` : ""}</p>
            <div className="mt-3"><JobControls job={job} report={report} after={after} /></div>

            <Section title="Brief"><p className="whitespace-pre-wrap text-sm">{job.brief || "No brief."}</p></Section>
            {job.expected_output && <Section title="Expected output"><p className="text-sm">{job.expected_output}</p></Section>}
            {job.result && <Section title="Result"><p className="whitespace-pre-wrap text-sm">{job.result}</p></Section>}

            <Section title="Depends on">
              {job.dependencies.length === 0 ? <p className="text-sm text-ink-dim">Nothing.</p> : (
                <ul className="space-y-1">
                  {job.dependencies.map((d) => (
                    <li key={d.id} className="flex items-center gap-2 text-sm">
                      <Badge tone={STATUS_TONE[d.status]}>{STATUS_WORD[d.status] ?? d.status}</Badge>
                      <button className="truncate text-left hover:text-cyan" onClick={() => pick(d.id)}>{d.title || d.id}</button>
                    </li>
                  ))}
                </ul>
              )}
            </Section>

            <Section title="Attempts">
              <ul className="space-y-1">
                {job.attempts.map((a) => (
                  <li key={a.id} className="flex items-center gap-2 text-sm">
                    <span className="w-16 text-ink-dim">Attempt {a.attempt}</span>
                    <Badge tone={STATUS_TONE[a.status]}>{STATUS_WORD[a.status] ?? a.status}</Badge>
                    {a.current ? <span className="text-xs text-ink-dim">this one</span> : <button className="text-xs text-cyan underline" onClick={() => pick(a.id)}>open</button>}
                    <span className="ml-auto text-xs text-ink-dim">{at(a.at)}</span>
                  </li>
                ))}
              </ul>
            </Section>

            <Section title="Approvals">
              {job.approvals.length === 0 ? <p className="text-sm text-ink-dim">None asked.</p> : (
                <ul className="space-y-1">
                  {job.approvals.map((a) => (
                    <li key={a.id} className="text-sm">
                      <Badge tone={a.outcome === "granted" ? "ok" : a.outcome === "pending" ? "warn" : "dim"}>{a.outcome}</Badge>{" "}
                      {a.action}{a.target ? ` · ${a.target}` : ""} <Link className="text-xs text-cyan underline" to="/approvals">Approvals</Link>
                    </li>
                  ))}
                </ul>
              )}
            </Section>

            <Section title="Log">
              {job.log.length === 0 ? <p className="text-sm text-ink-dim">Nothing logged yet.</p> : (
                <ul className="space-y-1.5">
                  {[...job.log].reverse().map((s, i) => (
                    <li key={`${s.at}${i}`} className="flex gap-2 text-xs">
                      <span className="w-24 shrink-0 text-ink-dim">{at(s.at)}</span>
                      <span className="w-16 shrink-0 text-ink-dim">{s.kind}</span>
                      <span className="min-w-0 break-words">{s.detail}</span>
                    </li>
                  ))}
                </ul>
              )}
            </Section>
          </>
        )}
      </aside>
    </>
  );
}

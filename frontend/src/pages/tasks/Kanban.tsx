import { useState } from "react";
import { Badge } from "../../components/ui";
import { STATUS_TONE, STATUS_WORD, groupBoard } from "../../lib/tasks";
import type { Board, BoardJob } from "../../lib/workTypes";
import { JobCard } from "./JobCard";
import type { Report } from "./JobControls";

interface Props {
  board: Board;
  open: (id: string) => void;
  report: Report;
  after: () => void;
}

/** The board's column tints: grey, blue, purple, amber, green. */
const LANE_TINT: Record<string, { head: string; edge: string; bg: string }> = {
  backlog: { head: "linear-gradient(180deg,#4a5a6c,#364454)", edge: "rgba(148,168,186,0.5)", bg: "rgba(148,168,186,0.10)" },
  todo: { head: "linear-gradient(180deg,#1aa3e8,#0a73b8)", edge: "rgba(0,191,255,0.6)", bg: "rgba(0,191,255,0.10)" },
  progress: { head: "linear-gradient(180deg,#8d63ff,#5d36c9)", edge: "rgba(137,92,255,0.7)", bg: "rgba(137,92,255,0.16)" },
  review: { head: "linear-gradient(180deg,#e0a03a,#a8680f)", edge: "rgba(255,181,71,0.6)", bg: "rgba(255,181,71,0.10)" },
  done: { head: "linear-gradient(180deg,#25b97b,#127a52)", edge: "rgba(32,217,138,0.6)", bg: "rgba(32,217,138,0.12)" },
};

function Column({ id, title, count, note, children }: { id: string; title: string; count: number; note?: string; children: React.ReactNode }) {
  const t = LANE_TINT[id] ?? LANE_TINT.backlog;
  return (
    <section
      className="flex min-h-[140px] flex-col overflow-hidden rounded-2xl border"
      style={{ borderColor: t.edge, backgroundColor: "#0a1a2e", backgroundImage: `linear-gradient(${t.bg}, ${t.bg})`, boxShadow: `0 0 18px ${t.edge}33` }}
      aria-label={title}
    >
      <header className="mb-3 px-4 py-2.5" style={{ background: t.head }}>
        <h2 className="font-display text-base font-bold text-white">{title} <span className="font-semibold">({count})</span></h2>
      </header>
      <div className="flex flex-1 flex-col px-3 pb-3">
      {note && <p className="mb-2 text-[11px] text-ink-dim">{note}</p>}
      <ul className="scroll max-h-[calc(100vh-22rem)] space-y-2 overflow-y-auto pr-0.5">{children}</ul>
      </div>
    </section>
  );
}

export function Kanban({ board, open, report, after }: Props) {
  const grouped = groupBoard(board.jobs);
  const [heldOpen, setHeldOpen] = useState(true);
  const card = (job: BoardJob) => (
    <JobCard key={job.id} job={job} zone={board.zone} open={open} report={report} after={after} />
  );
  const older = board.finished_total - board.finished_shown;
  return (
    <div className="space-y-4">
      <div className="grid items-start gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {grouped.lanes.map(({ lane, jobs }) => (
          <Column
            key={lane.id}
            id={lane.id}
            title={lane.title}
            count={jobs.length}
            note={lane.id === "done" && older > 0 ? `Newest ${board.finished_shown} of ${board.finished_total} finished` : undefined}
          >
            {jobs.length === 0 ? <li className="py-3 text-xs text-ink-dim">Nothing here.</li> : jobs.map(card)}
          </Column>
        ))}
      </div>
      <section className="glass p-3" aria-label="Paused, failed and cancelled">
        <button
          type="button"
          aria-expanded={heldOpen}
          onClick={() => setHeldOpen((v) => !v)}
          className="flex w-full items-center justify-between text-left"
        >
          <h2 className="font-display text-sm font-bold">
            Paused, failed and cancelled <span className="text-ink-dim">({grouped.heldCount})</span>
          </h2>
          <span className="text-xs text-ink-dim">{heldOpen ? "Hide" : "Show"}</span>
        </button>
        {heldOpen && (
          <div className="mt-3 grid gap-3 md:grid-cols-3">
            {grouped.held.map(({ status, jobs }) => (
              <div key={status}>
                <p className="mb-2 flex items-center gap-2 text-xs">
                  <Badge tone={STATUS_TONE[status]}>{STATUS_WORD[status]}</Badge>
                  <span className="text-ink-dim">{jobs.length}</span>
                </p>
                <ul className="space-y-2">
                  {jobs.length === 0 ? <li className="text-xs text-ink-dim">None.</li> : jobs.map(card)}
                </ul>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

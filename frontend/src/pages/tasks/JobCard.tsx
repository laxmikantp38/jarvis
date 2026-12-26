import { stamp } from "../../components/kit";
import { Face } from "../../components/Face";
import { dueText, progressOf, verificationWord, workspaceColour } from "../../lib/tasks";
import type { BoardJob } from "../../lib/workTypes";
import { JobControls } from "./JobControls";
import type { Report } from "./JobControls";

export function WorkspaceBadge({ job }: { job: Pick<BoardJob, "project" | "project_name"> }) {
  if (!job.project) return null;
  const colour = workspaceColour(job.project);
  return (
    <span
      className="inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold"
      style={{ background: `${colour}26`, color: colour }}
    >
      {job.project_name || job.project}
    </span>
  );
}

const PRIORITY_CHIP: Record<string, { word: string; css: string }> = {
  urgent: { word: "Urgent", css: "bg-[#FF4D5E]/15 text-[#D12B3D]" },
  high: { word: "High", css: "bg-[#FF4D5E]/15 text-[#D12B3D]" },
  normal: { word: "Medium", css: "bg-[#FFB547]/25 text-[#A8630A]" },
  low: { word: "Low", css: "bg-navy-900/10 text-navy-700" },
};

/** One job on the board, as the board draws it: a light card with title, workspace, priority, progress and the assignee. */
export function JobCard({ job, zone, open, report, after }: {
  job: BoardJob; zone: string; open: (id: string) => void; report: Report; after: () => void;
}) {
  const due = dueText(job, (iso) => stamp(iso, zone));
  const progress = progressOf(job);
  const showBar = job.status !== "created" && job.status !== "assigned" && (progress > 0 || job.status === "completed");
  const chip = PRIORITY_CHIP[job.priority] ?? PRIORITY_CHIP.normal;
  const colour = job.project ? workspaceColour(job.project) : "#5b6f86";
  return (
    <li>
      <div
        role="button"
        tabIndex={0}
        aria-label={`Open ${job.title}`}
        onClick={() => open(job.id)}
        onKeyDown={(e) => {
          // A key pressed on a control inside the card belongs to that control, not to the card.
          if (e.target !== e.currentTarget) return;
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            open(job.id);
          }
        }}
        className="cursor-pointer rounded-xl border border-white/40 bg-[#F1F6FC] p-3 text-left text-navy-950 shadow-[0_2px_10px_rgba(0,0,0,0.3)] hover:shadow-[0_0_14px_rgba(0,191,255,0.6)]"
      >
        <div className="flex items-start justify-between gap-2">
          <p className="line-clamp-2 text-[15px] font-bold leading-snug">{job.title}</p>
          {(job.status === "completed" || job.status === "verified") && <span aria-hidden className="text-lg font-bold text-[#12A56A]">&#10003;</span>}
        </div>
        {job.project && <p className="mt-0.5 text-sm font-semibold" style={{ color: colour }}>({job.project_name || job.project})</p>}
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          {job.status !== "completed" && <span className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-bold ${chip.css}`}><span aria-hidden className="h-2 w-2 rounded-full bg-current" />{chip.word}</span>}
          {verificationWord(job) && (
            <span title={job.verification_note || undefined} className={`rounded-md px-2 py-0.5 text-[11px] font-bold ${job.verification === "verified" ? "bg-[#20D98A]/20 text-[#0E8A57]" : job.verification === "failed_qa" ? "bg-[#FF4D5E]/15 text-[#D12B3D]" : "bg-navy-900/10 text-navy-700"}`}>
              {verificationWord(job)}
            </span>
          )}
          {job.attempt > 1 && <span className="rounded-md bg-navy-900/10 px-2 py-0.5 text-[11px] font-semibold text-navy-700">attempt {job.attempt}</span>}
          {due && <span className={`text-[11px] ${job.overdue ? "font-bold text-[#D12B3D]" : "text-navy-700"}`}>{due}</span>}
        </div>
        {showBar && (
          <div className="mt-2 flex items-center gap-2">
            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-navy-900/15" role="progressbar" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100}>
              <div className="h-full rounded-full" style={{ width: `${progress}%`, background: job.status === "completed" ? "#12A56A" : "#00A8E8" }} />
            </div>
            <span className="w-9 shrink-0 text-right text-[11px] font-bold">{progress}%</span>
          </div>
        )}
        <div className="mt-2 flex items-center justify-between gap-2">
          <span className="flex min-w-0 items-center gap-1.5 text-xs text-navy-700">
            <Face who={{ key: job.member, name: job.member_name, initials: job.initials, colour: job.colour }} size="sm" />
            <span className="truncate">{job.member_name}{job.requested_by_name ? ` · from ${job.requested_by_name.split(" ")[0]}` : ""}</span>
          </span>
          <JobControls job={job} report={report} after={after} light />
        </div>
      </div>
    </li>
  );
}

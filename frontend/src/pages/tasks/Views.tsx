import { Table, stamp } from "../../components/kit";
import { Person } from "../../components/Person";
import { Badge, Card, Empty, Progress } from "../../components/ui";
import { LANES, PRIORITY_TONE, STATUS_TONE, STATUS_WORD, byUrgency, dueText, progressOf, timelineOf, workloadOf } from "../../lib/tasks";
import type { Board } from "../../lib/workTypes";
import { WorkspaceBadge } from "./JobCard";
import { JobControls } from "./JobControls";
import type { Report } from "./JobControls";

interface Props {
  board: Board;
  open: (id: string) => void;
  report: Report;
  after: () => void;
}

export function ListView({ board, open, report, after }: Props) {
  if (!board.jobs.length) return <Card title="Every task"><Empty>No tasks yet. Create one with New task.</Empty></Card>;
  const rows = [...board.jobs].sort((a, b) => Number(b.open) - Number(a.open) || byUrgency(a, b));
  return (
    <Card title="Every task">
      <Table heads={["Task", "Workspace", "Assigned to", "Status", "Priority", "Deadline", "Progress", ""]}>
        {rows.map((j) => (
          <tr key={j.id} className="align-middle">
            <td className="max-w-[18rem] px-2 py-2">
              <button className="line-clamp-2 text-left font-semibold hover:text-cyan" onClick={() => open(j.id)}>{j.title}</button>
            </td>
            <td className="px-2 py-2"><WorkspaceBadge job={j} /></td>
            <td className="px-2 py-2">
              <span className="flex items-center gap-1.5 whitespace-nowrap">
                <Person name={j.member_name} initials={j.initials} colour={j.colour} size="sm" />{j.member_name}
              </span>
            </td>
            <td className="px-2 py-2"><Badge tone={STATUS_TONE[j.status]}>{STATUS_WORD[j.status] ?? j.status}</Badge></td>
            <td className="px-2 py-2"><Badge tone={PRIORITY_TONE[j.priority]}>{j.priority}</Badge></td>
            <td className={`whitespace-nowrap px-2 py-2 ${j.overdue ? "font-semibold text-bad" : "text-ink-dim"}`}>
              {dueText(j, (iso) => stamp(iso, board.zone)) || "-"}
            </td>
            <td className="w-28 px-2 py-2"><Progress value={progressOf(j)} /></td>
            <td className="px-2 py-2"><JobControls job={j} report={report} after={after} /></td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

export function Timeline({ board, open }: Pick<Props, "board" | "open">) {
  const { bars, from, to } = timelineOf(board.jobs, board.now);
  if (!bars.length) return <Card title="Timeline"><Empty>Nothing to plot yet.</Empty></Card>;
  const day = (t: number) => new Date(t).toLocaleDateString("en-IN", { day: "2-digit", month: "short", timeZone: board.zone });
  return (
    <Card title="Timeline" aside={<span className="text-xs text-ink-dim">{day(from)} to {day(to)}</span>}>
      <ul className="space-y-1.5">
        {bars.map(({ job, left, width, due }) => (
          <li key={job.id} className="grid items-center gap-2 md:grid-cols-[14rem_1fr]">
            <button className="truncate text-left text-xs font-semibold hover:text-cyan" onClick={() => open(job.id)}>{job.title}</button>
            <div className="relative h-5 rounded bg-white/5">
              <span
                className="absolute top-1 h-3 rounded"
                style={{ left: `${left}%`, width: `${Math.min(width, 100 - left)}%`, background: job.status === "failed" ? "#FF4D5E" : job.status === "completed" ? "#20D98A" : "#00BFFF" }}
                title={`${STATUS_WORD[job.status] ?? job.status}`}
              />
              {due !== null && (
                <span className="absolute top-0 h-5 w-0.5 bg-warn" style={{ left: `${Math.min(due, 100)}%` }} title="Deadline" />
              )}
            </div>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-[11px] text-ink-dim">Bars run from when a task started to when it finished (or now). The orange line is its deadline.</p>
    </Card>
  );
}

export function Workload({ board }: Pick<Props, "board">) {
  const loads = workloadOf(board.jobs, board.members);
  const biggest = Math.max(1, ...loads.map((l) => l.open));
  return (
    <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
      {loads.map(({ member, counts, open, overdue, urgent }) => (
        <Card key={member.key} title={member.name} aside={<span className="text-xs text-ink-dim">{member.title}</span>}>
          <div className="flex items-center gap-3">
            <Person name={member.name} initials={member.initials} colour={member.colour} />
            <div className="min-w-0 flex-1">
              <p className="font-display text-2xl font-bold">{open} <span className="text-sm font-normal text-ink-dim">open</span></p>
              <div className="mt-1 flex h-2 overflow-hidden rounded-full bg-white/10" style={{ width: `${(open / biggest) * 100}%` }}>
                {[...LANES.filter((l) => l.id !== "done").map((l) => [l.id, l.title] as const), ["paused", "Paused"] as const].map(([id], i) => (
                  <span key={id} style={{ flex: counts[id], background: ["#94A8BA", "#00BFFF", "#895CFF", "#FFB547", "#FF4D5E"][i] }} />
                ))}
              </div>
            </div>
          </div>
          <dl className="mt-3 grid grid-cols-3 gap-2 text-center text-xs">
            <div><dt className="text-ink-dim">Overdue</dt><dd className={`font-bold ${overdue ? "text-bad" : ""}`}>{overdue}</dd></div>
            <div><dt className="text-ink-dim">High priority</dt><dd className="font-bold">{urgent}</dd></div>
            <div><dt className="text-ink-dim">Paused</dt><dd className="font-bold">{counts.paused}</dd></div>
          </dl>
          <p className="mt-2 text-[11px] text-ink-dim">
            {LANES.filter((l) => l.id !== "done").map((l) => `${l.title} ${counts[l.id]}`).join(" · ")}
          </p>
        </Card>
      ))}
      {!loads.length && <Card title="Workload"><Empty>The team is not running.</Empty></Card>}
    </div>
  );
}

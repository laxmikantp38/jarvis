import { Link } from "react-router-dom";
import { ICON } from "../pages/command/parts";
import { useResource } from "../lib/resource";
import type { Board, BoardJob } from "../lib/workTypes";
import { ago } from "./kit";
import { Badge, Card } from "./ui";

const RUNNING = new Set(["planning", "in_progress", "under_review"]);
const QUEUED = new Set(["created", "assigned"]);
const WAITING = new Set(["waiting_approval", "waiting_input"]);

const TONE: Record<string, string> = { failed: "bad", completed: "ok", waiting_approval: "warn", waiting_input: "warn" };

/** The date as YYYY-MM-DD in the zone. */
const dayOf = (iso: string, zone: string) => new Date(iso).toLocaleDateString("en-CA", { timeZone: zone });

export function queueCounts(jobs: BoardJob[], zone: string, now = Date.now()) {
  const today = dayOf(new Date(now).toISOString(), zone);
  return {
    running: jobs.filter((j) => RUNNING.has(j.status)).length,
    queued: jobs.filter((j) => QUEUED.has(j.status)).length,
    waiting: jobs.filter((j) => WAITING.has(j.status)).length,
    failed: jobs.filter((j) => j.status === "failed" && j.finished_at && dayOf(j.finished_at, zone) === today).length,
  };
}

/** Running, queued, waiting on the owner and failed today, with the newest five jobs. */
export function QueueCard({ cue, zone }: { cue: unknown; zone: string }) {
  const { data, error } = useResource<Board>("/api/tasks/board?project=all", cue, 60_000);
  const jobs = Array.isArray(data?.jobs) ? data.jobs : [];
  const counts = queueCounts(jobs, data?.zone || zone);
  const newest = [...jobs].sort((a, b) => (b.created_at || "").localeCompare(a.created_at || "")).slice(0, 5);
  const tiles: [string, number, string][] = [
    ["Running", counts.running, "text-cyan"],
    ["Queued", counts.queued, "text-ink"],
    ["Waiting on you", counts.waiting, "text-warn"],
    ["Failed today", counts.failed, "text-bad"],
  ];
  return (
    <Card
      icon={ICON.layers}
      accent="#00BFFF"
      title={<Link to="/activity" className="hover:text-cyan">Queue</Link>}
      aside={<Link to="/activity" className="text-xs text-cyan hover:underline">Activity log</Link>}
    >
      {error && !data && <p role="alert" className="text-sm text-warn">The queue is not available: {error}</p>}
      <dl className="grid grid-cols-4 gap-2 text-center">
        {tiles.map(([label, n, tone]) => (
          <div key={label}>
            <dd className={`font-display text-xl font-bold ${n ? tone : "text-ink-dim"}`}>{n}</dd>
            <dt className="text-[11px] text-ink-dim">{label}</dt>
          </div>
        ))}
      </dl>
      {newest.length === 0 ? (
        <p className="mt-3 text-sm text-ink-dim">No jobs yet.</p>
      ) : (
        <ul className="mt-3 divide-y divide-white/5">
          {newest.map((j) => (
            <li key={j.id}>
              <Link to="/activity" className="flex items-center gap-2 py-1.5 text-xs hover:text-cyan">
                <span className="min-w-0 flex-1 truncate">{j.title}</span>
                <span className="shrink-0 text-ink-dim">{j.member_name}{j.created_at ? ` · ${ago(j.created_at)}` : ""}</span>
                <Badge tone={TONE[j.status] ?? (RUNNING.has(j.status) ? "cyan" : "dim")}>{j.status.replace(/_/g, " ")}</Badge>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

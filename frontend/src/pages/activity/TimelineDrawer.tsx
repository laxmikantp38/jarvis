import { useEffect, useRef } from "react";
import { stamp } from "../../components/kit";
import { Badge, Empty } from "../../components/ui";
import type { ActivityDetail, ActivityItem, ActivityJob } from "../../lib/activityTypes";
import { activityJobUrl } from "../../lib/api";
import { useResource } from "../../lib/resource";
import { STATUS_TONE, STATUS_WORD, nameOf, took } from "./parts";

const DOT: Record<string, string> = {
  command: "#00BFFF", job: "#8A5CF6", model: "#38BDF8", tool: "#F59E0B", qa: "#22C55E", approval: "#F97316", status: "#64748B", event: "#64748B",
};

function Mark({ kind, children }: { kind: string; children: React.ReactNode }) {
  return (
    <li className="relative pl-5">
      <span aria-hidden className="absolute left-[-5px] top-1.5 h-2.5 w-2.5 rounded-full" style={{ background: DOT[kind] ?? "#64748B", boxShadow: `0 0 8px ${DOT[kind] ?? "#64748B"}` }} />
      {children}
    </li>
  );
}

function Line({ item, names, zone }: { item: ActivityItem; names: Record<string, string>; zone: string }) {
  const when = <span className="mr-2 text-[11px] text-ink-dim">{stamp(item.at, zone)}</span>;
  switch (item.kind) {
    case "job":
      return <JobNode job={item.job} names={names} zone={zone} />;
    case "model":
      return (
        <Mark kind="model">
          <p className="text-sm">
            {when}<span className="font-semibold">Model</span> {item.provider}/{item.model}{" "}
            <Badge tone={STATUS_TONE[item.status]}>{item.status}</Badge>{" "}
            <span className="text-xs text-ink-dim">{took(item.latency_ms)}{item.tokens ? ` · ${item.tokens} tokens` : ""}</span>
            {item.fallback_from && <span className="ml-1"><Badge tone="warn">fallback from {item.fallback_from}</Badge></span>}
          </p>
          {item.error && <p className="text-xs text-bad">{item.error}</p>}
        </Mark>
      );
    case "tool":
      return (
        <Mark kind="tool">
          <p className="text-sm">
            {when}<span className="font-semibold">Tool</span> {item.tool}{" "}
            {item.result && <Badge tone={STATUS_TONE[item.result]}>{item.partial ? "partial" : item.result}</Badge>}{" "}
            {item.duration_ms > 0 && <span className="text-xs text-ink-dim">{took(item.duration_ms)}</span>}
          </p>
          {item.summary && <p className="break-words text-xs text-ink-dim">{item.summary}</p>}
        </Mark>
      );
    case "qa":
      return (
        <Mark kind="qa">
          <p className="text-sm">{when}<span className="font-semibold">QA result</span> <Badge tone={STATUS_TONE[item.verdict]}>{item.verdict}</Badge></p>
          {item.summary && <p className="text-xs text-ink-dim">{item.summary}</p>}
        </Mark>
      );
    case "approval":
      return (
        <Mark kind="approval">
          <p className="text-sm">{when}<span className="font-semibold">Approval {item.state.replace(/_/g, " ")}</span> {item.tool}{item.target ? `: ${item.target}` : ""}</p>
        </Mark>
      );
    case "status":
      return (
        <Mark kind="status">
          <p className="text-xs text-ink-dim">{when}Task {item.state}{item.text ? `: ${item.text}` : ""}</p>
        </Mark>
      );
    default:
      return (
        <Mark kind="event">
          <p className="text-xs text-ink-dim">{when}{item.type}{item.text ? `: ${item.text}` : ""}</p>
        </Mark>
      );
  }
}

function JobNode({ job, names, zone }: { job: ActivityJob; names: Record<string, string>; zone: string }) {
  return (
    <li className={job.level > 0 ? "relative ml-1 pl-4" : ""} data-testid={`job-${job.job_id}`}>
      <div className="glass px-3 py-2" style={{ borderColor: "#8A5CF655" }}>
        <p className="flex flex-wrap items-center gap-2 text-sm">
          <span className="label">{job.level === 0 ? "Job" : `Handed to · level ${job.level}`}</span>
          <span className="font-semibold">{nameOf(names, job.member)}</span>
          <Badge tone={STATUS_TONE[job.status]}>{STATUS_WORD[job.status] ?? job.status}</Badge>
          {job.duration_ms !== null && <span className="text-xs text-ink-dim">{took(job.duration_ms)}</span>}
        </p>
        <p className="mt-0.5 text-sm">{job.title}</p>
      </div>
      {job.items.length > 0 && (
        <ul className="mt-2 space-y-2 border-l border-cyan/25 pl-1">
          {job.items.map((item, n) => <Line key={`${item.kind}${item.at}${n}`} item={item} names={names} zone={zone} />)}
        </ul>
      )}
    </li>
  );
}

/** One lifecycle as a vertical timeline: command, jobs (children indented), models, tools, QA, approvals, outcome. */
export function TimelineDrawer({ id, zone, close }: { id: string; zone: string; close: () => void }) {
  const { data, error, loading } = useResource<ActivityDetail>(activityJobUrl(id));
  const panel = useRef<HTMLElement>(null);
  useEffect(() => {
    const opener = document.activeElement;
    panel.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") close(); };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
    };
  }, [close]);
  const names = data?.names ?? {};
  return (
    <>
      <div className="fixed inset-0 z-40 bg-black/50" onClick={close} aria-hidden />
      <aside
        ref={panel}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-label="Lifecycle"
        className="scroll fixed inset-y-0 right-0 z-50 w-full max-w-2xl overflow-y-auto border-l border-white/10 bg-navy-950 p-5 shadow-2xl outline-none"
      >
        <div className="flex items-start justify-between gap-3">
          <p className="label">Lifecycle {id}</p>
          <button className="rounded-lg border border-white/10 px-2.5 py-1 text-sm hover:bg-white/5" onClick={close} aria-label="Close lifecycle">Close</button>
        </div>
        {!data ? (
          <Empty>{loading ? "Loading..." : `${error || "Could not load."} It may have been pruned.`}</Empty>
        ) : (
          <ul className="mt-4 space-y-3">
            <Mark kind="command">
              <p className="label">Command</p>
              {data.command ? (
                <>
                  <p className="text-sm">"{data.command.text}"</p>
                  <p className="text-xs text-ink-dim">{stamp(data.command.at, zone)} · {data.command.channel}{data.command.workspace ? ` · ${data.command.workspace}` : ""}</p>
                </>
              ) : (
                <p className="text-sm text-ink-dim">Not started by an owner command (scheduled or internal work).</p>
              )}
            </Mark>
            <JobNode job={data.tree} names={names} zone={zone} />
            <Mark kind={data.outcome.status === "ok" ? "qa" : "approval"}>
              <p className="label">Outcome</p>
              <p className="text-sm"><Badge tone={STATUS_TONE[data.outcome.status]}>{STATUS_WORD[data.outcome.status] ?? data.outcome.status}</Badge></p>
              {data.outcome.result && <p className="mt-1 whitespace-pre-wrap text-sm">{data.outcome.result}</p>}
            </Mark>
          </ul>
        )}
      </aside>
    </>
  );
}

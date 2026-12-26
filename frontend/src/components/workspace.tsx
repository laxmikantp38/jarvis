import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { change } from "../lib/api";
import { colourOf, verbsFor } from "../lib/workspaces";
import type { JobRow, SiteHealth, SocialAccount } from "../lib/workspaceTypes";
import { Action } from "./Action";
import { Table, ago, stamp } from "./kit";
import { Badge, Empty } from "./ui";

export function WorkspaceDot({ workspace, name }: { workspace: string; name?: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: colourOf(workspace) }} aria-hidden />
      {name ?? workspace}
    </span>
  );
}

export function HealthBadge({ health }: { health: SiteHealth | undefined }) {
  if (!health) return <Badge>checking</Badge>;
  if (health.ok === null) return <Badge>no site</Badge>;
  if (health.ok) return <Badge tone="ok">up · {health.status} · {health.ms} ms</Badge>;
  return <Badge tone="bad">down · {health.error || `HTTP ${health.status}`} · {health.ms} ms</Badge>;
}

export function HealthLine({ health }: { health: SiteHealth | undefined }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <HealthBadge health={health} />
      {health && health.ok !== null && health.checked_at && (
        <span className="text-xs text-ink-dim">checked {ago(health.checked_at)}</span>
      )}
    </span>
  );
}

/** The accounts' names, links and state. Never a token: there is none to show. */
export function AccountsTable({ accounts }: { accounts: SocialAccount[] }) {
  if (!accounts.length) return <Empty>No social accounts are registered for this workspace.</Empty>;
  return (
    <Table heads={["Platform", "Handle", "Link", "State"]}>
      {accounts.map((a) => (
        <tr key={`${a.credential}|${a.platform}|${a.url}`}>
          <td className="px-2 py-2 capitalize">{a.platform}</td>
          <td className="px-2 py-2">
            {a.handle}
            {a.channel_id && <span className="block text-xs text-ink-dim">{a.channel_title} ({a.channel_id})</span>}
          </td>
          <td className="px-2 py-2">
            <a className="text-cyan underline" href={a.url} target="_blank" rel="noreferrer">{a.url.replace(/^https?:\/\/(www\.)?/, "")}</a>
          </td>
          <td className="px-2 py-2">
            <Badge tone={a.connected ? "ok" : "dim"}>{a.connected ? "connected" : "not connected"}</Badge>
          </td>
        </tr>
      ))}
    </Table>
  );
}

const STATUS_TONE: Record<string, string> = {
  completed: "ok", failed: "bad", cancelled: "dim", paused: "warn", waiting_approval: "warn", in_progress: "cyan",
};

/** Jobs with the same controls everywhere: pause, resume, cancel, retry through the guarded endpoint. */
export function JobsTable({ jobs, zone, done }: { jobs: JobRow[]; zone: string; done: (message: string) => void }) {
  if (!jobs.length) return <Empty>No jobs yet. Work given to this workspace appears here.</Empty>;
  return (
    <Table heads={["Job", "Who", "Status", "Priority", "Deadline", "Controls"]}>
      {jobs.map((j) => (
        <tr key={j.id} className="align-top">
          <td className="px-2 py-2">
            <p className="max-w-md">{j.title}</p>
            {j.result && !j.open && <p className="mt-0.5 max-w-md truncate text-xs text-ink-dim">{j.result}</p>}
          </td>
          <td className="px-2 py-2">{j.member}</td>
          <td className="px-2 py-2"><Badge tone={STATUS_TONE[j.status] ?? "dim"}>{j.status.replace(/_/g, " ")}</Badge></td>
          <td className="px-2 py-2">{j.priority}</td>
          <td className="px-2 py-2 whitespace-nowrap">{j.deadline ? stamp(j.deadline, zone) : "-"}</td>
          <td className="px-2 py-2">
            <span className="flex flex-wrap gap-1.5">
              {verbsFor(j).map((verb) => (
                <Action
                  key={verb}
                  label={verb[0].toUpperCase() + verb.slice(1)}
                  confirm={verb === "cancel" ? "Cancel this job and anything below it?" : undefined}
                  run={() => change("POST", `/api/jobs/${encodeURIComponent(j.id)}/${verb}`)}
                  done={done}
                />
              ))}
            </span>
          </td>
        </tr>
      ))}
    </Table>
  );
}

export function Note({ text }: { text: string }) {
  return text ? <p role="status" className="glass px-4 py-2 text-sm text-ok">{text}</p> : null;
}

export function PageHead({ title, sub, aside }: { title: string; sub: string; aside?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-3">
      <div>
        {/* The shell's top bar already shows the page title as the h1. */}
        <h2 className="sr-only">{title}</h2>
        <p className="text-sm text-ink-dim">{sub}</p>
      </div>
      {aside}
    </header>
  );
}

export function Unavailable({ what, error }: { what: string; error: string }) {
  return (
    <section className="glass p-4">
      <h2 className="label mb-2">{what} is not available</h2>
      <p className="text-sm text-ink-dim">{error.replace(/[.\s]+$/, "")}. Restart the service, or <Link className="text-cyan underline" to="/">go back</Link>.</p>
    </section>
  );
}

import { useState } from "react";
import { Action } from "../../components/Action";
import { Form } from "../../components/Form";
import { BUTTON, FIELD, ago } from "../../components/kit";
import { Badge, Card, Empty } from "../../components/ui";
import { change } from "../../lib/api";
import { RUN_TONE, RUN_WORD } from "../../lib/dev";
import type { DevJob, RepoCard as RepoCardData } from "../../lib/dev";

function Jobs({ title, rows, none }: { title: string; rows: DevJob[]; none: string }) {
  return (
    <div>
      <p className="label mb-1">{title}</p>
      {rows.length ? (
        <ul className="space-y-1.5 text-sm">
          {rows.map((j) => (
            <li key={j.id}>
              <p className="flex flex-wrap items-center gap-2">
                <Badge tone={RUN_TONE[j.status] ?? "cyan"}>{RUN_WORD[j.status] ?? j.status.replace(/_/g, " ")}</Badge>
                <span className="min-w-0 flex-1 truncate">{j.title}</span>
                <span className="text-xs text-ink-dim">{j.member_name} · {ago(j.finished_at || j.created_at)}</span>
              </p>
              {j.result && <p className="ml-1 mt-0.5 truncate text-xs text-ink-dim">{j.result}</p>}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-ink-dim">{none}</p>
      )}
    </div>
  );
}

/** Two jobs this page can ask for. Neither pushes, commits or deploys: the page has no such control. */
function Ask({ repo, done }: { repo: RepoCardData; done: (message: string) => void }) {
  const [investigating, setInvestigating] = useState(false);
  const [note, setNote] = useState("");
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        <Action label="Run tests" run={() => change("POST", "/api/dev/jobs", { repo: repo.key, kind: "tests" })} done={done} />
        <button className={BUTTON} aria-expanded={investigating} onClick={() => setInvestigating(!investigating)}>
          Investigate an issue
        </button>
      </div>
      {investigating && (
        <Form
          label="Ask the developer"
          reset={() => setNote("")}
          submit={() => change("POST", "/api/dev/jobs", { repo: repo.key, kind: "investigate", note })}
          onDone={(m) => { setInvestigating(false); done(m); }}
        >
          <input
            className={`${FIELD} min-w-[14rem] flex-1`}
            placeholder="What is wrong?"
            aria-label={`What to investigate in ${repo.name}`}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        </Form>
      )}
    </div>
  );
}

export function RepoCard({ repo, done }: { repo: RepoCardData; done: (message: string) => void }) {
  const s = repo.state;
  if (s.error) {
    return (
      <Card title={repo.name}>
        <p role="alert" className="text-sm text-bad">This repository cannot be read: {s.error}</p>
      </Card>
    );
  }
  return (
    <Card title={repo.name} aside={<Badge tone="cyan">{s.branch}</Badge>}>
      <div className="space-y-4">
        <p className="text-sm">
          {s.changes_total ? (
            <span className="text-warn">{s.changes_total} uncommitted {s.changes_total === 1 ? "change" : "changes"}</span>
          ) : (
            <span className="text-ok">Working tree clean</span>
          )}
        </p>
        {!!s.changes?.length && (
          <ul className="scroll max-h-28 overflow-y-auto font-mono text-xs text-ink-dim">
            {s.changes.map((c) => <li key={c.path}><span className="mr-2 text-ink">{c.state}</span>{c.path}</li>)}
            {(s.changes_total ?? 0) > s.changes.length && <li>and {(s.changes_total ?? 0) - s.changes.length} more</li>}
          </ul>
        )}
        <div>
          <p className="label mb-1">Latest commits</p>
          {s.commits?.length ? (
            <ul className="space-y-1 text-sm">
              {s.commits.map((c) => (
                <li key={c.hash} className="flex gap-2">
                  <code className="shrink-0 text-xs text-cyan">{c.hash}</code>
                  <span className="min-w-0 flex-1 truncate">{c.subject}</span>
                  <span className="shrink-0 text-xs text-ink-dim">{ago(c.at)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <Empty>No commits yet.</Empty>
          )}
        </div>
        <div>
          <p className="label mb-1">Scripts</p>
          {s.scripts?.length ? (
            <p className="flex flex-wrap gap-1.5">{s.scripts.map((n) => <Badge key={n}>{n}</Badge>)}</p>
          ) : (
            <p className="text-sm text-ink-dim">No package.json scripts.</p>
          )}
        </div>
        <Jobs title="Open developer and QA jobs" rows={repo.open_jobs} none="None open." />
        <Jobs title="Last QA and test runs" rows={repo.last_runs} none="No run yet." />
        <Ask repo={repo} done={done} />
      </div>
    </Card>
  );
}

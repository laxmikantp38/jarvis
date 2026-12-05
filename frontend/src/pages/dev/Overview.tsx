import { useState } from "react";
import type { ReactNode } from "react";
import { Action } from "../../components/Action";
import { Form } from "../../components/Form";
import { FIELD, ago } from "../../components/kit";
import { Card, Empty, StatusChip } from "../../components/ui";
import { change } from "../../lib/api";
import type { RepoCard } from "../../lib/dev";

const readable = (repos: RepoCard[]) => repos.filter((r) => !r.state.error);

const SELECT = `${FIELD} min-w-[12rem]`;

function Row({ k, children }: { k: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[9rem_1fr] items-center gap-3 border-t border-white/10 py-3 text-[15px]">
      <dt className="text-ink-dim">{k}</dt>
      <dd className="min-w-0 truncate font-medium">{children}</dd>
    </div>
  );
}

/** The board's repository card: code icon, name, then key and value rows from the repository and its last runs. */
function RepoSummary({ repo }: { repo: RepoCard }) {
  const s = repo.state;
  const last = s.commits?.[0];
  const runs = [...repo.last_runs].sort((a, b) => Date.parse(b.finished_at) - Date.parse(a.finished_at));
  const run = runs[0];
  return (
    <Card className="p-6 !border-[#3b9bff]/60 !bg-[linear-gradient(165deg,rgba(59,155,255,0.2),#0a1a2e_70%)] !shadow-[0_0_24px_rgba(59,155,255,0.3)]">
      <div className="mb-4 flex items-center gap-4">
        <span className="grid h-14 w-14 shrink-0 place-items-center rounded-2xl bg-[#1d6fe8]/25 text-[#3b9bff] ring-1 ring-[#3b9bff]/50" aria-hidden>
          <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M8 7l-5 5 5 5M16 7l5 5-5 5M14 4l-4 16" /></svg>
        </span>
        <div className="min-w-0">
          <p className="truncate font-display text-xl font-bold">{repo.name}</p>
          <p className="text-sm text-ink-dim">{repo.key}</p>
        </div>
      </div>
      <dl>
        <Row k="Active Branch">{s.branch}</Row>
        <Row k="Last Commit">{last ? `${last.subject} · ${ago(last.at)}` : "No commits yet"}</Row>
        <Row k="Uncommitted">
          {s.changes_total ? (
            <span className="text-warn">{s.changes_total} uncommitted {s.changes_total === 1 ? "change" : "changes"}</span>
          ) : (
            <span className="text-ok">Working tree clean</span>
          )}
        </Row>
        <Row k="Last Run">
          {run ? (
            <span className="inline-flex items-center gap-2">
              <StatusChip tone={run.status === "completed" ? "ok" : "bad"}>{run.status === "completed" ? "Success" : "Failed"}</StatusChip>
              <span className="truncate text-sm font-normal text-ink-dim">{run.title} &middot; {ago(run.finished_at)}</span>
            </span>
          ) : (
            <span className="text-ink-dim">No QA or test run yet</span>
          )}
        </Row>
      </dl>
    </Card>
  );
}

const ICON: Record<string, { bg: string; fg: string; path: string }> = {
  commit: { bg: "#1d6fe8", fg: "#cfe6ff", path: "M12 8a4 4 0 100 8 4 4 0 000-8zM3 12h5M16 12h5" },
  ok: { bg: "#20D98A", fg: "#04111f", path: "M5 12.5l4.5 4.5L19 7.5" },
  bad: { bg: "#FF4D5E", fg: "#fff", path: "M6 6l12 12M18 6L6 18" },
  open: { bg: "#00BFFF", fg: "#04111f", path: "M12 7v5l3 2" },
};

/** The right column: the repository's commits and its team jobs, newest first, each with a coloured icon. */
function Recent({ repo }: { repo: RepoCard }) {
  const rows = [
    ...(repo.state.commits ?? []).map((c) => ({ id: `c${c.hash}`, kind: "commit", title: c.subject, by: c.author, at: c.at, label: `Commit #${c.hash}` })),
    ...repo.last_runs.map((j) => ({ id: j.id, kind: j.status === "completed" ? "ok" : "bad", title: j.title, by: j.member_name, at: j.finished_at, label: j.status === "completed" ? "Passed" : "Failed" })),
    ...repo.open_jobs.map((j) => ({ id: j.id, kind: "open", title: j.title, by: j.member_name, at: j.created_at, label: "In progress" })),
  ].sort((a, b) => Date.parse(b.at) - Date.parse(a.at)).slice(0, 6);
  return (
    <Card title="Recent Activity" className="p-6 !border-violet/50 !bg-[linear-gradient(165deg,rgba(137,92,255,0.16),#0a1a2e_70%)] !shadow-[0_0_24px_rgba(137,92,255,0.25)]">
      {rows.length ? (
        <ul className="space-y-5">
          {rows.map((r) => {
            const icon = ICON[r.kind];
            return (
              <li key={r.id} className="flex items-center gap-4">
                <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl" style={{ background: icon.bg, boxShadow: `0 0 12px ${icon.bg}88` }} aria-hidden>
                  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke={icon.fg} strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"><path d={icon.path} /></svg>
                </span>
                <div className="min-w-0">
                  <p className="truncate font-semibold">{r.title}</p>
                  <p className="truncate text-xs text-ink-dim">{r.label} &middot; {r.by || "unknown"} &middot; {ago(r.at)}</p>
                </div>
              </li>
            );
          })}
        </ul>
      ) : (
        <Empty>No commits or runs yet.</Empty>
      )}
    </Card>
  );
}

/** Two requests for the chosen repository. Neither pushes, commits or deploys: there is no such control. */
function Requests({ repo, done }: { repo: RepoCard; done: (message: string) => void }) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-3">
        <Action label="Run Tests" className="btn-glow rounded-xl px-5 py-2 text-sm font-bold disabled:opacity-50" run={() => change("POST", "/api/dev/jobs", { repo: repo.key, kind: "tests" })} done={done} />
        <button type="button" className="btn-glow rounded-xl px-5 py-2 text-sm font-bold" aria-expanded={open} onClick={() => setOpen(!open)}>
          Investigate an issue
        </button>
      </div>
      {open && (
        <Form
          label="Ask the developer"
          reset={() => setNote("")}
          submit={() => change("POST", "/api/dev/jobs", { repo: repo.key, kind: "investigate", note })}
          onDone={(m) => { setOpen(false); done(m); }}
        >
          <input className={`${FIELD} min-w-[14rem] flex-1`} placeholder="What is wrong?" aria-label={`What to investigate in ${repo.name}`} value={note} onChange={(e) => setNote(e.target.value)} />
        </Form>
      )}
    </div>
  );
}

/** The board's Overview: Repository and Branch selectors, the repository card and Recent Activity. */
export function DevOverview({ repos, done }: { repos: RepoCard[]; done: (message: string) => void }) {
  const ok = readable(repos);
  const [pick, setPick] = useState("");
  const repo = ok.find((r) => r.key === pick) ?? ok[0];
  const broken = repos.filter((r) => r.state.error);
  if (!repos.length) return <Card><Empty>No repository is configured for this workspace.</Empty></Card>;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
        <label className="flex items-center gap-3 text-sm text-ink-dim">
          Repository
          <select className={SELECT} value={repo?.key ?? ""} onChange={(e) => setPick(e.target.value)} disabled={!ok.length}>
            {ok.map((r) => <option key={r.key} value={r.key}>{r.name}</option>)}
          </select>
        </label>
        <label className="flex items-center gap-3 text-sm text-ink-dim">
          Branch
          <select className={SELECT} value="b" disabled><option value="b">{repo?.state.branch ?? "-"}</option></select>
        </label>
      </div>
      {broken.map((r) => (
        <p key={r.key} role="alert" className="glass px-4 py-2 text-sm text-bad">This repository cannot be read: {r.state.error}</p>
      ))}
      {repo && (
        <div className="grid items-start gap-4 xl:grid-cols-2">
          <div className="space-y-4">
            <RepoSummary repo={repo} />
            <Requests repo={repo} done={done} />
          </div>
          <Recent repo={repo} />
        </div>
      )}
    </div>
  );
}

/** Every commit of every readable repository, newest first. */
export function Commits({ repos }: { repos: RepoCard[] }) {
  const rows = readable(repos)
    .flatMap((r) => (r.state.commits ?? []).map((c) => ({ ...c, repo: r.name })))
    .sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
  return (
    <Card title="Commits">
      {rows.length ? (
        <ul className="divide-y divide-white/10">
          {rows.map((c) => (
            <li key={`${c.repo}${c.hash}`} className="flex items-center gap-3 py-2.5 text-sm">
              <code className="shrink-0 text-cyan">{c.hash}</code>
              <span className="min-w-0 flex-1 truncate">{c.subject}</span>
              <StatusChip tone="cyan">{c.repo}</StatusChip>
              <span className="shrink-0 text-xs text-ink-dim">{c.author} &middot; {ago(c.at)}</span>
            </li>
          ))}
        </ul>
      ) : (
        <Empty>No commits yet.</Empty>
      )}
    </Card>
  );
}

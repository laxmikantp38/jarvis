/** Development Center: what the server reads from each repository and from the team's jobs. */

export interface RepoState {
  error?: string;
  branch?: string;
  changes_total?: number;
  changes?: { state: string; path: string }[];
  commits?: { hash: string; author: string; at: string; subject: string }[];
  scripts?: string[];
}

export interface DevJob {
  id: string;
  member: string;
  member_name: string;
  title: string;
  status: string;
  created_at: string;
  finished_at: string;
  result: string;
}

export interface RepoCard {
  key: string;
  name: string;
  project: string;
  state: RepoState;
  open_jobs: DevJob[];
  last_runs: DevJob[];
}

export interface DevDoc {
  project: string;
  repos: RepoCard[];
}

export const devUrl = (project: string, fresh = false): string =>
  `/api/dev?project=${encodeURIComponent(project)}${fresh ? "&fresh=true" : ""}`;

export interface Summary {
  repos: number;
  broken: number;
  changes: number;
  open: number;
  lastRun: DevJob | null;
}

/** The strip at the top: how many repositories, how many are unreadable, and the newest finished run. */
export function summarise(repos: RepoCard[]): Summary {
  const runs = repos.flatMap((r) => r.last_runs).sort((a, b) => Date.parse(b.finished_at) - Date.parse(a.finished_at));
  return {
    repos: repos.length,
    broken: repos.filter((r) => r.state.error).length,
    changes: repos.reduce((sum, r) => sum + (r.state.changes_total ?? 0), 0),
    open: repos.reduce((sum, r) => sum + r.open_jobs.length, 0),
    lastRun: runs[0] ?? null,
  };
}

export const RUN_TONE: Record<string, string> = { completed: "ok", failed: "bad" };
export const RUN_WORD: Record<string, string> = { completed: "finished", failed: "failed" };

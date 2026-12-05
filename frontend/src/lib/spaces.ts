import { useResource } from "./resource";
import type { Overview } from "./types";

export interface SocialAccount {
  platform: string;
  handle: string;
  url: string;
  connected: boolean;
}

/** One workspace as the Command Center shows it. */
export interface Space {
  key: string;
  name: string;
  objective: string;
  site: string;
  division: string;
  social: SocialAccount[];
  open: number;
  in_progress: number;
  completed: number;
}

interface Listed {
  key: string;
  name: string;
  objective?: string;
  site?: string;
  division?: string;
  social_accounts?: SocialAccount[];
  counts?: { open: number; in_progress: number; completed: number };
}

/** The workspaces with their counts: from /api/workspaces, else from the overview's project cards. */
export function useSpaces(overview: Overview | null, cue: unknown): Space[] {
  const listed = useResource<{ workspaces?: Listed[] }>("/api/workspaces", cue, 60_000);
  const found = listed.data?.workspaces;
  if (found?.length) {
    return found.map((w) => ({
      key: w.key,
      name: w.name,
      objective: w.objective ?? "",
      site: w.site ?? "",
      division: w.division ?? "business",
      social: w.social_accounts ?? [],
      open: w.counts?.open ?? 0,
      in_progress: w.counts?.in_progress ?? 0,
      completed: w.counts?.completed ?? 0,
    }));
  }
  return (overview?.project_cards ?? []).map((p) => ({
    key: p.key, name: p.name, objective: "", site: "", division: "business", social: [],
    open: p.open, in_progress: p.in_progress, completed: p.completed,
  }));
}

/** Completion share of a workspace's tasks, 0-100. */
export function progressOf(s: Pick<Space, "open" | "completed">): number {
  const total = s.open + s.completed;
  return total ? Math.round((s.completed / total) * 100) : 0;
}

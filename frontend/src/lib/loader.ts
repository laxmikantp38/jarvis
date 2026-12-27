import type { Overview } from "./types";

export interface LoaderOptions {
  fetchOverview: (project: string) => Promise<Overview>;
  getProject: () => string;
  onData: (data: Overview) => void;
  onError: (message: string) => void;
  /** The server says the asked-for project does not exist and answered for another. */
  onProjectCorrected: (key: string) => void;
}

/**
 * Loads the overview. An answer older than the one on the page, or for a project no longer chosen, is
 * dropped. One that is newer than the page is always used, even when a later request is already on its
 * way: otherwise a slow answer in a busy minute would never be shown at all.
 */
export function createLoader(options: LoaderOptions): () => Promise<void> {
  let latest = 0;
  let shown = 0;
  return async () => {
    const mine = ++latest;
    const asked = options.getProject();
    try {
      const body = await options.fetchOverview(asked);
      if (mine < shown || asked !== options.getProject()) return;
      shown = mine;
      if (body.project !== asked) options.onProjectCorrected(body.project);
      options.onData(body);
    } catch (failure) {
      if (mine !== latest) return;
      options.onError(failure instanceof Error ? failure.message : "Could not load.");
    }
  };
}

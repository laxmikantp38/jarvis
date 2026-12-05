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
 * Loads the overview, and only the newest request is ever allowed to change the page:
 * an older answer arriving late (data or failure) is dropped, so it cannot overwrite
 * fresher data or show an error over it.
 */
export function createLoader(options: LoaderOptions): () => Promise<void> {
  let latest = 0;
  return async () => {
    const mine = ++latest;
    const asked = options.getProject();
    try {
      const body = await options.fetchOverview(asked);
      if (mine !== latest) return;
      if (body.project !== asked) options.onProjectCorrected(body.project);
      options.onData(body);
    } catch (failure) {
      if (mine !== latest) return;
      options.onError(failure instanceof Error ? failure.message : "Could not load.");
    }
  };
}

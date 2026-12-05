import { describe, expect, it, vi } from "vitest";
import { debounceMax } from "./debounce";
import { createLoader } from "./loader";
import type { Overview } from "./types";

const body = (project: string, tag: string) => ({ project, name: tag }) as unknown as Overview;

function setup() {
  const resolvers: ((v: Overview | Error) => void)[] = [];
  const data: Overview[] = [];
  const errors: string[] = [];
  const corrected: string[] = [];
  let project = "all";
  const load = createLoader({
    fetchOverview: () =>
      new Promise<Overview>((resolve, reject) =>
        resolvers.push((v) => (v instanceof Error ? reject(v) : resolve(v))),
      ),
    getProject: () => project,
    onData: (d) => data.push(d),
    onError: (m) => errors.push(m),
    onProjectCorrected: (k) => corrected.push(k),
  });
  return { load, resolvers, data, errors, corrected, set: (p: string) => (project = p) };
}

describe("load sequence", () => {
  it("drops an older answer that arrives after a newer one", async () => {
    const t = setup();
    const first = t.load();
    const second = t.load();
    t.resolvers[1](body("all", "new"));
    await second;
    t.resolvers[0](body("all", "old"));
    await first;
    expect(t.data.map((d) => (d as unknown as { name: string }).name)).toEqual(["new"]);
  });

  it("ignores a stale failure for a previous project", async () => {
    const t = setup();
    const first = t.load();
    t.set("bazaar");
    const second = t.load();
    t.resolvers[1](body("bazaar", "fresh"));
    await second;
    t.resolvers[0](new Error("old failed"));
    await first;
    expect(t.errors).toEqual([]);
    expect(t.data).toHaveLength(1);
  });

  it("reports a failure of the newest request", async () => {
    const t = setup();
    const p = t.load();
    t.resolvers[0](new Error("down"));
    await p;
    expect(t.errors).toEqual(["down"]);
  });

  it("falls back when the server answers for another project", async () => {
    const t = setup();
    t.set("gone");
    const p = t.load();
    t.resolvers[0](body("all", "x"));
    await p;
    expect(t.corrected).toEqual(["all"]);
  });
});

describe("debounceMax", () => {
  it("fires within the max wait even when calls never stop", () => {
    vi.useFakeTimers();
    const run = vi.fn();
    const d = debounceMax(run, 250, 1000);
    for (let t = 0; t < 1200; t += 100) {
      d.call();
      vi.advanceTimersByTime(100);
    }
    expect(run).toHaveBeenCalled();
    d.cancel();
    vi.useRealTimers();
  });

  it("waits for quiet when calls stop", () => {
    vi.useFakeTimers();
    const run = vi.fn();
    const d = debounceMax(run, 250, 1000);
    d.call();
    vi.advanceTimersByTime(200);
    expect(run).not.toHaveBeenCalled();
    vi.advanceTimersByTime(100);
    expect(run).toHaveBeenCalledTimes(1);
    vi.useRealTimers();
  });
});

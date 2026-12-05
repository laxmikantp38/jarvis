import { describe, expect, it, vi } from "vitest";
import { openStream } from "./api";
import { ALL, dedupeOutcomes, feedOf, filterByProject, rememberProject, rememberedProject } from "./filter";
import type { LiveEvent } from "./types";

class FakeSource {
  static all: FakeSource[] = [];
  readyState = 1;
  onopen: (() => void) | null = null;
  onmessage: ((m: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  listeners = new Map<string, (m: MessageEvent) => void>();
  closed = false;
  constructor(public url: string) {
    FakeSource.all.push(this);
  }
  addEventListener(type: string, fn: (m: MessageEvent) => void) {
    this.listeners.set(type, fn);
  }
  close() {
    this.closed = true;
  }
  send(id: number, type = "task.created") {
    const data = JSON.stringify({ id, at: "", type, member: "", job_id: "", project: "", data: {} });
    this.listeners.get(type)?.({ data } as MessageEvent);
  }
}

const make = (url: string) => new FakeSource(url) as unknown as EventSource;

describe("openStream", () => {
  it("reconnects from the last event seen and never repeats one", () => {
    FakeSource.all = [];
    const seen: number[] = [];
    const status: boolean[] = [];
    const queue: (() => void)[] = [];
    openStream({
      onEvent: (e) => seen.push(e.id),
      onStatus: (s) => status.push(s),
      types: ["task.created"],
      makeSource: make,
      wait: (run) => queue.push(run),
    });
    const first = FakeSource.all[0];
    expect(first.url).toBe("/api/events/stream");
    first.send(5);
    first.send(5); // a replayed duplicate
    first.send(4); // older than what was seen
    first.readyState = 2;
    first.onerror?.();
    expect(status.at(-1)).toBe(false);
    expect(first.closed).toBe(true);
    queue.shift()?.();
    const second = FakeSource.all[1];
    expect(second.url).toBe("/api/events/stream?after=5");
    second.send(6);
    expect(seen).toEqual([5, 6]);
    expect(status.at(-1)).toBe(true);
  });

  it("lets the browser retry an interrupted connection without opening another", () => {
    FakeSource.all = [];
    openStream({ types: [], onEvent: () => {}, onStatus: () => {}, makeSource: make, wait: () => {} });
    FakeSource.all[0].readyState = 0;
    FakeSource.all[0].onerror?.();
    expect(FakeSource.all).toHaveLength(1);
  });

  it("tells the caller about a gap and stops when closed", () => {
    FakeSource.all = [];
    const onGap = vi.fn();
    const stop = openStream({ types: [], onEvent: () => {}, onStatus: () => {}, onGap, makeSource: make, wait: () => {} });
    FakeSource.all[0].listeners.get("stream.gap")?.({} as MessageEvent);
    expect(onGap).toHaveBeenCalled();
    stop();
    expect(FakeSource.all[0].closed).toBe(true);
  });
});

const ev = (id: number, project: string): LiveEvent => ({
  id, at: "", type: "task.created", member: "", job_id: "", project, data: {},
});

describe("project filter", () => {
  const events = [ev(1, "ghumr"), ev(2, "bazaar"), ev(3, ""), ev(4, "bazaar")];

  it("keeps everything for all, and only the chosen project otherwise", () => {
    expect(filterByProject(events, ALL)).toHaveLength(4);
    expect(filterByProject(events, "bazaar").map((e) => e.id)).toEqual([2, 4]);
  });

  it("orders the feed newest first and caps it", () => {
    expect(feedOf(events, ALL, 2).map((e) => e.id)).toEqual([4, 3]);
  });

  it("remembers the selection and falls back to all", () => {
    window.localStorage.clear();
    expect(rememberedProject()).toBe(ALL);
    rememberProject("bazaar");
    expect(rememberedProject()).toBe("bazaar");
    expect(rememberedProject(["ghumr"])).toBe(ALL);
  });
});

describe("stream edge cases", () => {
  it("listens for exactly the types it is given", () => {
    FakeSource.all = [];
    openStream({ types: ["a.b", "c.d"], onEvent: () => {}, onStatus: () => {}, makeSource: make, wait: () => {} });
    expect([...FakeSource.all[0].listeners.keys()].sort()).toEqual(["a.b", "c.d", "stream.gap"]);
  });

  it("accepts lower ids after a gap and after a reset log", () => {
    FakeSource.all = [];
    const seen: number[] = [];
    const queue: (() => void)[] = [];
    openStream({
      types: ["task.created"],
      onEvent: (e) => seen.push(e.id),
      onStatus: () => {},
      makeSource: make,
      wait: (run) => queue.push(run),
    });
    const first = FakeSource.all[0];
    first.send(100);
    first.listeners.get("stream.gap")?.({} as MessageEvent);
    first.send(50);
    first.readyState = 2;
    first.onerror?.();
    queue.shift()?.();
    FakeSource.all[1].send(3); // the log restarted: ids are lower than the last seen
    FakeSource.all[1].send(4);
    expect(seen).toEqual([100, 50, 3, 4]);
  });
});

describe("outcome lines", () => {
  const at = (s: number) => new Date(Date.UTC(2026, 10, 28, 9, 0, s)).toISOString();
  const e = (id: number, type: string, job: string, s: number): LiveEvent => ({
    id, at: at(s), type, member: "", job_id: job, project: "", data: {},
  });

  it("shows one line per finished job", () => {
    const events = [e(1, "task.completed", "j1", 0), e(2, "agent.completed", "j1", 0), e(3, "agent.completed", "j2", 0)];
    expect(dedupeOutcomes(events).map((x) => x.id)).toEqual([1, 3]);
  });

  it("keeps an agent line from a different moment", () => {
    const events = [e(1, "task.completed", "j1", 0), e(2, "agent.started", "j1", 30)];
    expect(dedupeOutcomes(events)).toHaveLength(2);
  });
});

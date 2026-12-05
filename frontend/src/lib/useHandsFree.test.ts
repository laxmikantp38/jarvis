import { afterEach, describe, expect, it, vi } from "vitest";
import { openStream } from "./api";
import { UNKNOWN, VOICE_COLOURS, onVoiceEvent, resetVoiceLive, setVoiceMuted, voiceKnown, voiceNow, voiceOf } from "./useHandsFree";

afterEach(() => {
  resetVoiceLive();
  vi.unstubAllGlobals();
});

describe("the service voice store", () => {
  it("reads a server state and ignores anything malformed", () => {
    expect(voiceOf({ state: "muted", muted: true, member: "", mic_ok: false, level: 0, text: "Muted" })).toMatchObject({ state: "muted", muted: true, text: "Muted" });
    expect(voiceOf({ state: "shouting" })).toBeNull();
    expect(voiceOf(null)).toBeNull();
    expect(voiceOf({ state: "speaking", level: 7 })?.level).toBe(1);
  });

  it("follows voice.state events", () => {
    expect(voiceKnown()).toBe(false);
    expect(voiceNow()).toBe(UNKNOWN);
    onVoiceEvent({ state: "speaking", member: "Zoya", level: 0.4, mic_ok: true, text: "Zoya is speaking" });
    expect(voiceKnown()).toBe(true);
    expect(voiceNow()).toMatchObject({ state: "speaking", member: "Zoya", level: 0.4 });
    onVoiceEvent({ state: "nonsense" });
    expect(voiceNow().state).toBe("speaking");
  });

  it("mutes through the API and takes the answer as the new state", async () => {
    const fetchMock = vi.fn(async () => ({ ok: true, json: async () => ({ state: "muted", muted: true, mic_ok: false, text: "Muted" }) }));
    vi.stubGlobal("fetch", fetchMock);
    expect(await setVoiceMuted(true)).toBe(true);
    expect(fetchMock).toHaveBeenCalledWith("/api/voice/live", expect.objectContaining({ method: "POST", body: JSON.stringify({ muted: true }) }));
    expect(voiceNow().state).toBe("muted");
  });

  it("has the spec's colour for each state", () => {
    expect(VOICE_COLOURS.muted).toBe("#ff3366");
    expect(VOICE_COLOURS.listening).toBe("#00d4ff");
    expect(VOICE_COLOURS.wake).toBe("#ffb547");
    expect(VOICE_COLOURS.thinking).toBe("#ff6b00");
    expect(VOICE_COLOURS.speaking).toBe("#20d98a");
    expect(VOICE_COLOURS.error).toBe("#ff3355");
  });
});

class FakeSource {
  static all: FakeSource[] = [];
  readyState = 1;
  onopen: (() => void) | null = null;
  onmessage: ((m: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  listeners = new Map<string, (m: MessageEvent) => void>();
  constructor(public url: string) {
    FakeSource.all.push(this);
  }
  addEventListener(type: string, fn: (m: MessageEvent) => void) {
    this.listeners.set(type, fn);
  }
  close() {}
  send(id: number, type: string) {
    const data = JSON.stringify({ id, at: "", type, member: "", job_id: "", project: "", data: {} });
    this.listeners.get(type)?.({ data } as MessageEvent);
  }
}

describe("broadcast events on the stream", () => {
  it("delivers every id-0 broadcast and never resumes from one", () => {
    FakeSource.all = [];
    const seen: string[] = [];
    const queue: (() => void)[] = [];
    openStream({
      types: ["task.created", "voice.state"],
      onEvent: (e) => seen.push(`${e.type}:${e.id}`),
      onStatus: () => {},
      makeSource: (url) => new FakeSource(url) as unknown as EventSource,
      wait: (run) => queue.push(run),
    });
    const first = FakeSource.all[0];
    first.send(9, "task.created");
    first.send(0, "voice.state");
    first.send(0, "voice.state");
    first.send(10, "task.created");
    expect(seen).toEqual(["task.created:9", "voice.state:0", "voice.state:0", "task.created:10"]);
    first.readyState = 2;
    first.onerror?.();
    queue.shift()?.();
    expect(FakeSource.all[1].url).toBe("/api/events/stream?after=10");
  });
});

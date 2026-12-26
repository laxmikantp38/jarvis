import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { CommandBar } from "./CommandBar";
import { setTarget } from "../lib/talkTarget";
import { STOP_SPEAKING, VOICE_COMMAND } from "../lib/voice";

vi.mock("../lib/live", () => ({ useLive: () => ({ lastEvent: null, refresh: vi.fn(), overview: { name: "Chief Name" } }) }));

const MEMBERS = [
  { key: "chief", name: "Chief Name", title: "Chief of Staff", initials: "CN", colour: "#7cc4ff", photo: "" },
  { key: "producer", name: "Zoya Mirza", title: "Video Editor", initials: "ZM", colour: "#bbb", photo: "" },
];

let calls: { url: string; body: unknown }[];
let answered: boolean;
let playing: { onended: (() => void) | null; paused: boolean }[];

const line = (id: number, speaker: string, text: string) => ({ id, at: `09:0${id}`, day: "5 Dec", speaker, text, job: "", kind: "text", payload: null });

beforeEach(() => {
  window.localStorage.clear();
  setTarget("chief");
  calls = [];
  answered = false;
  playing = [];
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:reply", revokeObjectURL: () => undefined }));
  vi.stubGlobal(
    "Audio",
    class {
      onended: (() => void) | null = null;
      onerror: (() => void) | null = null;
      paused = false;
      play() {
        playing.push(this);
        return Promise.resolve(); // plays until it is stopped
      }
      pause() {
        this.paused = true;
      }
    },
  );
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
      const ok = (body: unknown) => ({ ok: true, status: 200, json: async () => body, blob: async () => new Blob(["RIFF"]) });
      if (url.startsWith("/api/conversation/live")) return ok({ members: {} });
      if (url.startsWith("/api/conversation?")) {
        const who = new URL(url, "http://x").searchParams.get("member") ?? "";
        const messages = [line(1, who, `earlier from ${who}`)];
        if (who === "producer" && answered) messages.push(line(2, "you", "what are you working on?"), line(3, "producer", "The jhumki reel."));
        return ok({ messages, more: false, cursor: 1 });
      }
      if (url === "/api/team") return ok({ online: true, members: MEMBERS });
      if (url === "/api/voice/profile") return ok({ profile: { spoken_replies: false, pronounce: {} }, members: { producer: "VOICE-ZOYA" } });
      if (url === "/api/command") {
        answered = true;
        return ok({ ok: true, lines: [], job: "j1" });
      }
      return ok({});
    }),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("a hands-free command goes to Zoya's thread and her reply is spoken in her voice, with spoken replies off", async () => {
  render(<CommandBar />);
  await waitFor(() => expect(calls.some((c) => c.url === "/api/voice/profile")).toBe(true));
  act(() => {
    window.dispatchEvent(new CustomEvent(VOICE_COMMAND, { detail: { text: "what are you working on?", member: "producer" } }));
  });
  await waitFor(() => expect(calls.some((c) => c.url === "/api/command")).toBe(true));
  expect(calls.find((c) => c.url === "/api/command")?.body).toEqual({ text: "what are you working on?", member: "producer" });
  expect(await screen.findByText("The jhumki reel.")).toBeTruthy();
  await waitFor(() => expect(calls.some((c) => c.url === "/api/voice/speak")).toBe(true));
  const spoken = calls.filter((c) => c.url === "/api/voice/speak").map((c) => c.body);
  expect(spoken).toEqual([{ text: "The jhumki reel.", voice: "VOICE-ZOYA" }]); // what was already there is not read

  await waitFor(() => expect(playing).toHaveLength(1));
  act(() => {
    window.dispatchEvent(new CustomEvent(STOP_SPEAKING));
  });
  expect(playing[0].paused).toBe(true);
});

it("with the system OFF, the refusal line is spoken", async () => {
  const base = fetch as unknown as (url: string, init?: RequestInit) => Promise<unknown>;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/command") {
        calls.push({ url, body: JSON.parse(String(init?.body)) });
        return { ok: true, status: 200, json: async () => ({ ok: true, lines: ["I'm switched off; turn me on from the header."], job: "" }) };
      }
      return base(url, init);
    }),
  );
  render(<CommandBar />);
  await waitFor(() => expect(calls.some((c) => c.url === "/api/voice/profile")).toBe(true));
  act(() => {
    window.dispatchEvent(new CustomEvent(VOICE_COMMAND, { detail: { text: "status", member: "chief" } }));
  });
  await waitFor(() => expect(calls.some((c) => c.url === "/api/voice/speak")).toBe(true));
  expect(calls.find((c) => c.url === "/api/voice/speak")?.body).toEqual({ text: "I'm switched off; turn me on from the header." });
});

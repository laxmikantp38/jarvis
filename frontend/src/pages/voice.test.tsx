import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { AiRegistry } from "../lib/types";
import type { StudioAsset } from "../lib/studio";
import type { CapabilityRow, VoiceDoc } from "../lib/voice";
import { AiControl } from "./AiControl";
import { Capabilities } from "./ai/Capabilities";
import { Voice } from "./ai/Voice";
import { Gallery } from "./studio/Gallery";
import { CommandBar } from "../components/CommandBar";
import { playAudio } from "../lib/voice";

vi.mock("../lib/live", () => ({ useLive: () => ({ lastEvent: null, refresh: vi.fn(), overview: null }), ALL: "all" }));

const HINDI = "Magpie-Multilingual.HI-IN.Aria";
const ARIA = "Magpie-Multilingual.EN-US.Aria";
const MIA = "Magpie-Multilingual.EN-US.Mia";
const SARAH = "EXAVITQu4vr4xnSDxMaL";

let voiceDoc: VoiceDoc;
let capabilityRows: CapabilityRow[];
let calls: { method: string; url: string; body: unknown }[];
let refuse: ((url: string) => { status: number; body: unknown } | null) | null;

const row = (id: string, status: CapabilityRow["status"], model: string, reason: string): CapabilityRow => ({
  id, label: id.replace("_", " "), status, provider: "NVIDIA", model, checked_at: "2026-11-29T05:00:00+00:00", reason,
});

beforeEach(() => {
  voiceDoc = {
    profile: {
      hindi: HINDI, english: MIA, rate: 1, spoken_replies: false, eleven_english: SARAH, eleven_hindi: SARAH,
      pronounce: { GHUMR: { en: "Ghoomar", hi: "घूमर" }, Railzy: { en: "Rail-zee" } },
    },
    voices: [
      { name: HINDI, language: "hi-IN", label: "Aria" },
      { name: ARIA, language: "en-US", label: "Aria" },
      { name: MIA, language: "en-US", label: "Mia" },
    ],
    error: "",
    eleven_voices: [{ name: SARAH, label: "Sarah" }, { name: "JBFqnCBsd6RMkjVDRZzb", label: "George" }],
    eleven_error: "",
    engine: {
      primary: "ElevenLabs", fallback: "NVIDIA Magpie", primary_ready: true, primary_paused: false, last_engine: "",
      usage: { elevenlabs: { today: 120, total: 3400, calls: 9 } },
    },
  };
  capabilityRows = [
    row("tts", "works", "Magpie TTS Multilingual", "tts: 140 voices listed"),
    row("voice_cloning", "needs request", "Magpie Zero-Shot", "an access request is needed"),
    row("ai_video", "unavailable", "Cosmos3 Nano", "the Cosmos endpoint answers 404 for this key"),
    row("avatar", "needs local GPU", "Audio2Face-3D", "needs a 3D renderer and a local GPU"),
  ];
  calls = [];
  refuse = null;
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:sample", revokeObjectURL: () => undefined }));
  vi.stubGlobal("Audio", class {
    onended: (() => void) | null = null;
    onerror: (() => void) | null = null;
    play() { return Promise.resolve().then(() => this.onended?.()); }
  });
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, url, body: typeof init?.body === "string" ? JSON.parse(init.body) : init?.body });
    const custom = refuse?.(url);
    if (custom) return { ok: custom.status < 400, status: custom.status, json: async () => custom.body };
    if (url === "/api/voice/speak") return { ok: true, status: 200, blob: async () => new Blob(["RIFF"]) };
    if (url === "/api/voice/profile") return { ok: true, status: 200, json: async () => ({ ok: true, profile: voiceDoc.profile }) };
    if (url === "/api/voice") return { ok: true, status: 200, json: async () => voiceDoc };
    if (url.startsWith("/api/ai/capabilities")) return { ok: true, status: 200, json: async () => ({ ok: true, capabilities: capabilityRows }) };
    return { ok: true, status: 200, json: async () => ({}) };
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("lists the real voices per language, with the saved ones selected", async () => {
  render(<Voice done={vi.fn()} />);
  const english = (await screen.findByLabelText("English voice")) as HTMLSelectElement;
  expect(english.value).toBe(MIA);
  expect(within(english).getAllByRole("option").map((o) => o.textContent)).toEqual(["Aria", "Mia"]);
  const hindi = screen.getByLabelText("Hindi voice") as HTMLSelectElement;
  expect(hindi.value).toBe(HINDI);
  expect(within(hindi).getAllByRole("option")).toHaveLength(1);
  expect(screen.getByText("3 voices")).toBeTruthy();
});

it("plays a short sample in the chosen voice, even before it is saved", async () => {
  render(<Voice done={vi.fn()} />);
  fireEvent.change(await screen.findByLabelText("English voice"), { target: { value: ARIA } });
  fireEvent.click(screen.getAllByRole("button", { name: "Test voice" })[3]);
  await waitFor(() => expect(calls.some((c) => c.url === "/api/voice/speak")).toBe(true));
  expect(calls.find((c) => c.url === "/api/voice/speak")?.body).toEqual({ sample: "en-US", voice: ARIA });
});

it("says why a sample could not be played", async () => {
  render(<Voice done={vi.fn()} />);
  await screen.findByLabelText("English voice");
  refuse = (url) => (url === "/api/voice/speak" ? { status: 502, body: { ok: false, message: "speech synthesis failed: no route" } } : null);
  fireEvent.click(screen.getAllByRole("button", { name: "Test voice" })[0]);
  expect(await screen.findByText("speech synthesis failed: no route")).toBeTruthy();
});

it("saves the voice, speed and spoken-replies choice", async () => {
  const done = vi.fn();
  render(<Voice done={done} />);
  fireEvent.change(await screen.findByLabelText("English voice"), { target: { value: ARIA } });
  fireEvent.change(screen.getByLabelText("Speaking speed"), { target: { value: "1.2" } });
  fireEvent.click(screen.getByRole("switch", { name: "Read replies aloud by default" }));
  fireEvent.click(screen.getByRole("button", { name: "Save voice" }));
  await waitFor(() => expect(done).toHaveBeenCalledWith("Voice saved."));
  expect(calls.find((c) => c.method === "POST" && c.url === "/api/voice/profile")?.body).toEqual({
    hindi: HINDI, english: ARIA, rate: 1.2, spoken_replies: true, eleven_english: SARAH, eleven_hindi: SARAH,
    pronounce: { GHUMR: { en: "Ghoomar", hi: "घूमर" }, Railzy: { en: "Rail-zee" } },
  });
});

it("shows the engine order, its state and the characters spoken, with the quota caveat", async () => {
  render(<Voice done={vi.fn()} />);
  expect(await screen.findByText("ElevenLabs (primary) → NVIDIA Magpie (fallback)")).toBeTruthy();
  expect(screen.getByText("ElevenLabs ready")).toBeTruthy();
  expect(screen.getByText(/ElevenLabs 120 today, 3,400 in all; NVIDIA Magpie none yet/)).toBeTruthy();
  expect(screen.getByText(/cannot read the ElevenLabs quota/)).toBeTruthy();
});

it("says when ElevenLabs is paused or has no key", async () => {
  voiceDoc = { ...voiceDoc, engine: { ...voiceDoc.engine, primary_paused: true } };
  const first = render(<Voice done={vi.fn()} />);
  expect(await screen.findByText("ElevenLabs paused")).toBeTruthy();
  first.unmount();
  voiceDoc = { ...voiceDoc, engine: { ...voiceDoc.engine, primary_ready: false } };
  render(<Voice done={vi.fn()} />);
  expect(await screen.findByText("ElevenLabs key missing")).toBeTruthy();
});

it("lists the ElevenLabs voices and tests the chosen one", async () => {
  render(<Voice done={vi.fn()} />);
  const english = (await screen.findByLabelText("ElevenLabs English voice")) as HTMLSelectElement;
  expect(within(english).getAllByRole("option").map((o) => o.textContent)).toEqual(["Default voice", "Sarah", "George"]);
  fireEvent.change(english, { target: { value: "JBFqnCBsd6RMkjVDRZzb" } });
  fireEvent.click(screen.getAllByRole("button", { name: "Test voice" })[0]);
  await waitFor(() => expect(calls.some((c) => c.url === "/api/voice/speak")).toBe(true));
  expect(calls.find((c) => c.url === "/api/voice/speak")?.body).toEqual({ sample: "en-US", voice: "JBFqnCBsd6RMkjVDRZzb" });
});

it("edits the pronunciation list and saves it", async () => {
  const done = vi.fn();
  render(<Voice done={done} />);
  await screen.findByLabelText("ElevenLabs English voice");
  fireEvent.click(screen.getByRole("button", { name: "Remove Railzy" }));
  fireEvent.click(screen.getByRole("button", { name: "Add word" }));
  const words = screen.getAllByLabelText("Word");
  fireEvent.change(words[words.length - 1], { target: { value: "Naxova" } });
  const english = screen.getAllByLabelText("Say in English");
  fireEvent.change(english[english.length - 1], { target: { value: "Nax-oh-va" } });
  fireEvent.click(screen.getByRole("button", { name: "Save voice" }));
  await waitFor(() => expect(done).toHaveBeenCalledWith("Voice saved."));
  const sent = calls.find((c) => c.method === "POST" && c.url === "/api/voice/profile")?.body as { pronounce: unknown };
  expect(sent.pronounce).toEqual({ GHUMR: { en: "Ghoomar", hi: "घूमर" }, Naxova: { en: "Nax-oh-va" } });
});

it("keeps the saved voices usable when the server's list cannot be read", async () => {
  voiceDoc = { ...voiceDoc, voices: [], error: "cannot list voices" };
  render(<Voice done={vi.fn()} />);
  expect(await screen.findByText(/The voice list could not be read \(cannot list voices\)/)).toBeTruthy();
  expect((screen.getByLabelText("English voice") as HTMLSelectElement).value).toBe(MIA);
  expect(screen.getByText("list unavailable")).toBeTruthy();
});

it("shows every capability with its status, provider, model, time and reason", async () => {
  render(<Capabilities zone="Asia/Kolkata" done={vi.fn()} />);
  expect(await screen.findByText("tts: 140 voices listed")).toBeTruthy();
  expect(screen.getByText("works")).toBeTruthy();
  expect(screen.getByText("needs request")).toBeTruthy();
  expect(screen.getByText("unavailable")).toBeTruthy();
  expect(screen.getByText("needs local GPU")).toBeTruthy();
  expect(screen.getByText("Cosmos3 Nano")).toBeTruthy();
  expect(screen.getByText("the Cosmos endpoint answers 404 for this key")).toBeTruthy();
  expect(screen.getAllByText("NVIDIA")).toHaveLength(4);
  expect(screen.queryByText("never")).toBeNull();
});

it("checks again on demand and shows the new answer", async () => {
  const done = vi.fn();
  render(<Capabilities zone="UTC" done={done} />);
  await screen.findByText("Cosmos3 Nano");
  capabilityRows = capabilityRows.map((r) =>
    r.id === "ai_video" ? { ...r, status: "works", reason: "the Cosmos endpoint answers for this key" } : r);
  fireEvent.click(screen.getByRole("button", { name: "Check again" }));
  expect(await screen.findByText("the Cosmos endpoint answers for this key")).toBeTruthy();
  expect(calls.some((c) => c.method === "POST" && c.url === "/api/ai/capabilities/check")).toBe(true);
  expect(done).toHaveBeenCalledWith("Capabilities checked.");
});

it("offers the Voice and Capabilities tabs in the AI Control Center and opens them", async () => {
  const registry: AiRegistry = {
    kinds: ["openai-compatible"], capabilities: ["chat"],
    limits: { max_models: 4, timeout_min: 10, timeout_max: 1800, timeout_default: 300 },
    providers: [], models: [], suggestions: {}, employees: [], shared_lists: [],
  };
  const inner = fetch as unknown as (url: string, init?: RequestInit) => Promise<unknown>;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) =>
    url === "/api/ai" ? { ok: true, status: 200, json: async () => registry } : inner(url, init)));
  render(<MemoryRouter initialEntries={["/ai?tab=capabilities"]}><AiControl /></MemoryRouter>);
  expect(screen.getByRole("tab", { name: "Voice" })).toBeTruthy();
  expect(await screen.findByText("tts: 140 voices listed")).toBeTruthy();
  fireEvent.click(screen.getByRole("tab", { name: "Voice" }));
  expect(await screen.findByLabelText("Hindi voice")).toBeTruthy();
});

const asset = (over: Partial<StudioAsset>): StudioAsset => ({
  id: "v1", brand: "ghumr", brand_name: "GHUMR", kind: "video", title: "Reel", product_title: "Kurta", product_url: "",
  status: "draft", caption: "", created_at: new Date().toISOString(), url: "/media/v1.mp4", published: {}, errors: {},
  notes: [], provider: "template-ffmpeg", generator: "", ...over,
});

it("labels an edited-stills video as a template video, never as AI footage", () => {
  render(<Gallery title="My Videos" assets={[asset({ generator: "template" })]} none="none" done={vi.fn()} />);
  expect(screen.getByText("Template video (not AI footage)")).toBeTruthy();
  expect(screen.queryByText(/AI footage \(/)).toBeNull();
});

it("labels Cosmos output as AI footage and an unlabelled old video with nothing", () => {
  render(<Gallery title="My Videos" assets={[asset({ id: "a", generator: "nvidia-cosmos" }), asset({ id: "b", title: "Old" })]} none="none" done={vi.fn()} />);
  expect(screen.getByText("AI footage (NVIDIA Cosmos)")).toBeTruthy();
  expect(screen.queryByText("Template video (not AI footage)")).toBeNull();
});

it("never labels an image as a template video", () => {
  render(<Gallery title="Assets" assets={[asset({ kind: "image", generator: "template", url: "/media/i.jpg" })]} none="none" done={vi.fn()} />);
  expect(screen.queryByText("Template video (not AI footage)")).toBeNull();
});

it("offers Auto / Hinglish as the default voice language, sent as an empty hint", () => {
  render(<MemoryRouter><CommandBar /></MemoryRouter>);
  fireEvent.click(screen.getByRole("button", { name: "More options" }));
  const language = screen.getByLabelText("Voice language") as HTMLSelectElement;
  expect(language.value).toBe("");
  expect(within(language).getAllByRole("option").map((o) => o.textContent)).toContain("Auto / Hinglish");
});

it("stops a playing clip when asked, and finishes it", async () => {
  const paused = vi.fn();
  vi.stubGlobal("Audio", class {
    onended: (() => void) | null = null;
    onerror: (() => void) | null = null;
    pause = paused;
    play() { return new Promise<void>(() => undefined); } // never ends by itself
  });
  const clip = playAudio(new Blob(["x"]));
  clip.stop();
  await clip.finished;
  expect(paused).toHaveBeenCalled();
});

it("starts minimised to an icon, opens from it, and remembers the open size", async () => {
  window.localStorage.clear();
  vi.stubGlobal("fetch", vi.fn(async (url: string) => ({
    ok: true, status: 200,
    json: async () => (url.startsWith("/api/talk") || url.startsWith("/api/conversation") ? { talk: [], messages: [] } : url === "/api/voice/profile" ? { profile: voiceDoc.profile } : {}),
  })));
  const first = render(<MemoryRouter><CommandBar /></MemoryRouter>);
  // Every visit starts minimised: only the round icon at the bottom shows.
  expect(screen.queryByRole("complementary", { name: "Conversation" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /Open conversation/ }));
  const panel = () => screen.getByRole("complementary", { name: "Conversation" });
  expect(panel()).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Maximise conversation" }));
  expect(panel().className).toContain("85vh");
  expect(window.localStorage.getItem("assistant.conversationSize")).toBe("max");
  fireEvent.click(screen.getByRole("button", { name: "Minimise conversation" }));
  expect(screen.queryByRole("complementary", { name: "Conversation" })).toBeNull();
  first.unmount();
  render(<MemoryRouter><CommandBar /></MemoryRouter>);
  expect(screen.queryByRole("complementary", { name: "Conversation" })).toBeNull(); // still starts as the icon
  fireEvent.click(screen.getByRole("button", { name: /Open conversation/ }));
  expect(panel().className).toContain("85vh"); // reopens at the size last chosen
  fireEvent.click(screen.getByRole("button", { name: "Restore conversation" }));
  expect(screen.getByRole("button", { name: "Maximise conversation" })).toBeTruthy();
  window.localStorage.clear();
});

import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { CommandBar } from "./CommandBar";
import { openChat, setTarget } from "../lib/talkTarget";

vi.mock("../lib/live", () => ({ useLive: () => ({ lastEvent: null, refresh: vi.fn(), overview: { name: "Chief Name" } }) }));

const MEMBERS = [
  { key: "chief", name: "Chief Name", title: "Chief", initials: "CN", colour: "#7cc4ff", photo: "" },
  { key: "engineer", name: "Ravi Sharma", title: "Engineer", initials: "RS", colour: "#aaa", photo: "" },
  { key: "manager", name: "Meera Kapoor", title: "Manager", initials: "MK", colour: "#bbb", photo: "" },
];

let calls: { method: string; url: string; body: unknown }[];
let live: Record<string, { last: number; speaker: string; busy: boolean }>;

const thread = (who: string) => ({
  messages: [
    { id: 1, at: "09:00", day: "30 Nov", speaker: "you", text: `hello ${who}`, job: "", kind: "text", payload: null },
    { id: 2, at: "09:01", day: "30 Nov", speaker: who, text: `hi from ${who}`, job: "", kind: "text", payload: null },
  ],
  more: false,
  cursor: 1,
});

beforeEach(() => {
  window.localStorage.clear();
  setTarget("chief");
  calls = [];
  live = {};
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ method, url, body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
      const ok = (body: unknown) => ({ ok: true, status: 200, json: async () => body });
      if (url.startsWith("/api/conversation/live")) return ok({ members: live });
      if (url.startsWith("/api/conversation?")) return ok(thread(new URL(url, "http://x").searchParams.get("member") ?? ""));
      if (url === "/api/team") return ok({ online: true, members: MEMBERS });
      if (url === "/api/command") return ok({ ok: true, lines: [], job: "j1" });
      return ok({});
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const openPanel = async () => {
  fireEvent.click(screen.getByLabelText(/Open conversation/));
  await screen.findByRole("group", { name: "Talking to" });
};

it("switches threads from the picker and remembers the pick", async () => {
  render(<CommandBar />);
  await openPanel();
  expect(await screen.findByText("hi from chief")).toBeTruthy();
  fireEvent.click(await screen.findByLabelText("Ravi Sharma"));
  expect(await screen.findByText("hi from engineer")).toBeTruthy();
  expect(screen.queryByText("hi from chief")).toBeNull();
  expect(calls.some((c) => c.url.startsWith("/api/conversation?member=engineer"))).toBe(true);
  expect(window.localStorage.getItem("assistant.talkTo")).toBe("engineer");
  expect(screen.getByPlaceholderText("Message Ravi Sharma…")).toBeTruthy();
});

it("sends the picked member with the message", async () => {
  setTarget("manager");
  render(<CommandBar />);
  const box = (await screen.findByPlaceholderText("Message Meera Kapoor…")) as HTMLInputElement;
  fireEvent.change(box, { target: { value: "what are you working on?" } });
  fireEvent.click(screen.getByLabelText("Send"));
  await waitFor(() => expect(calls.some((c) => c.url === "/api/command")).toBe(true));
  expect(calls.find((c) => c.url === "/api/command")?.body).toEqual({ text: "what are you working on?", member: "manager" });
});

it("sends nothing extra when talking to the chief", async () => {
  render(<CommandBar />);
  const box = (await screen.findByPlaceholderText("Message Chief Name…")) as HTMLInputElement;
  fireEvent.change(box, { target: { value: "status please" } });
  fireEvent.click(screen.getByLabelText("Send"));
  await waitFor(() => expect(calls.some((c) => c.url === "/api/command")).toBe(true));
  expect(calls.find((c) => c.url === "/api/command")?.body).toEqual({ text: "status please" });
});

it("shows a dot on a member who posted since the thread was last viewed", async () => {
  live = { manager: { last: 9, speaker: "manager", busy: false }, engineer: { last: 4, speaker: "you", busy: false } };
  render(<CommandBar />);
  await openPanel();
  expect(await screen.findByLabelText("Meera Kapoor has a new message")).toBeTruthy();
  expect(screen.queryByLabelText("Ravi Sharma has a new message")).toBeNull();
  fireEvent.click(screen.getByLabelText("Meera Kapoor"));
  await waitFor(() => expect(screen.queryByLabelText("Meera Kapoor has a new message")).toBeNull());
  expect(JSON.parse(window.localStorage.getItem("assistant.talkSeen") ?? "{}").manager).toBe(9);
});

it("opens the panel on a member from a Message button elsewhere", async () => {
  render(<CommandBar />);
  expect(screen.queryByRole("group", { name: "Talking to" })).toBeNull();
  act(() => openChat("engineer"));
  expect(await screen.findByRole("group", { name: "Talking to" })).toBeTruthy();
  expect(await screen.findByText("hi from engineer")).toBeTruthy();
  expect(screen.getByLabelText("Ravi Sharma").getAttribute("aria-pressed")).toBe("true");
});

it("shows that the member is typing while a chat job runs", async () => {
  live = { engineer: { last: 2, speaker: "you", busy: true } };
  setTarget("engineer");
  render(<CommandBar />);
  await openPanel();
  expect(await screen.findByText("Ravi Sharma is typing")).toBeTruthy();
});

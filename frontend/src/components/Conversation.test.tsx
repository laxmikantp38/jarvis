import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ConversationTools } from "./Conversation";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const page = (more: boolean, messages: { id: number; text: string }[] = []) => ({
  ok: true,
  json: async () => ({ messages: messages.map((m) => ({ ...m, at: "09:00", speaker: "you", job: "" })), more, cursor: 5 }),
});

it("shows Load earlier only when older messages exist", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => page(false)));
  render(<ConversationTools shown={3} onReset={() => undefined} />);
  await waitFor(() => expect(fetch).toHaveBeenCalled());
  expect(screen.queryByText("Load earlier")).toBeNull();
  cleanup();
  vi.stubGlobal("fetch", vi.fn(async () => page(true)));
  render(<ConversationTools shown={3} onReset={() => undefined} />);
  expect(await screen.findByText("Load earlier")).toBeTruthy();
});

it("loads the page before the cursor and starts a new conversation", async () => {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: { method?: string }) => {
      calls.push(`${init?.method ?? "GET"} ${url}`);
      return url.includes("before=5") ? page(false, [{ id: 2, text: "an older line" }]) : page(true);
    }),
  );
  const reset = vi.fn();
  render(<ConversationTools shown={3} onReset={reset} />);
  fireEvent.click(await screen.findByText("Load earlier"));
  expect(await screen.findByText("an older line")).toBeTruthy();
  expect(calls.some((c) => c.includes("before=5"))).toBe(true);
  fireEvent.click(screen.getByText("New conversation"));
  await waitFor(() => expect(reset).toHaveBeenCalled());
  expect(calls).toContain("POST /api/conversation/new");
});

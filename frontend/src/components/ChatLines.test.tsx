import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ChatLines, Markdown, preview } from "./Conversation";
import type { TalkLine } from "../lib/types";

let event: { id: number; type: string } | null = null;
vi.mock("../lib/live", () => ({ useLive: () => ({ lastEvent: event }) }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  event = null;
});

const card: TalkLine = {
  id: 7,
  at: "09:00",
  speaker: "chief",
  text: "Search /d/x for files?",
  job: "j1",
  kind: "approval",
  payload: {
    approval_id: "0dbc904e",
    summary: "Search /d/x for files?",
    risk: "Changes your PC",
    details: "run a command-line command on the PC\nfind /d/x",
    level: 2,
    expires_at: "2099-01-01T00:00:00Z",
  },
};

function server(history: { id: string; outcome: string }[] = []) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: { method?: string }) => {
      calls.push(`${init?.method ?? "GET"} ${url}`);
      if (url === "/api/approvals") {
        const open = history.length === 0 ? [{ id: "0dbc904e", expires_at: "2099-01-01T00:00:00Z" }] : [];
        return { ok: true, json: async () => ({ pending: open, history }) };
      }
      return { ok: true, json: async () => ({ ok: true, message: "Approved" }) };
    }),
  );
  return calls;
}

it("shows an approval as a card with the risk, buttons and a details toggle", async () => {
  server();
  render(<ChatLines lines={[card]} onSend={() => undefined} />);
  expect(await screen.findByText("Search /d/x for files?")).toBeTruthy();
  expect(screen.getByText("Changes your PC")).toBeTruthy();
  expect(screen.queryByText(/find \/d\/x/)).toBeNull();
  fireEvent.click(screen.getByText("Details"));
  expect(screen.getByText(/find \/d\/x/)).toBeTruthy();
  expect(screen.getByText("Approve")).toBeTruthy();
  expect(screen.getByText("Decline")).toBeTruthy();
});

it("calls the guarded endpoints from the buttons", async () => {
  const calls = server();
  render(<ChatLines lines={[card]} onSend={() => undefined} />);
  fireEvent.click(await screen.findByText("Approve"));
  await waitFor(() => expect(calls).toContain("POST /api/approvals/0dbc904e/approve"));
  fireEvent.click(await screen.findByText("Decline"));
  await waitFor(() => expect(calls).toContain("POST /api/approvals/0dbc904e/deny"));
});

it("turns into Approved in place once the server says it was decided", async () => {
  server([{ id: "0dbc904e", outcome: "granted" }]);
  render(<ChatLines lines={[card]} onSend={() => undefined} />);
  expect(await screen.findByText("Approved")).toBeTruthy();
  expect(screen.queryByText("Approve")).toBeNull();
});

it("re-reads the approvals when an approval event arrives", async () => {
  const calls = server();
  const { rerender } = render(<ChatLines lines={[card]} onSend={() => undefined} />);
  await waitFor(() => expect(calls.filter((c) => c === "GET /api/approvals").length).toBe(1));
  event = { id: 5, type: "approval.approved" };
  rerender(<ChatLines lines={[{ ...card }]} onSend={() => undefined} />);
  await waitFor(() => expect(calls.filter((c) => c === "GET /api/approvals").length).toBe(2));
});

it("sends a chip's text when it is tapped", () => {
  const sent: string[] = [];
  const chips: TalkLine = { at: "09:00", speaker: "chief", text: "Did you mean:", job: "", kind: "suggestions", payload: { items: ["status", "plan"] } };
  render(<ChatLines lines={[chips]} onSend={(t) => sent.push(t)} />);
  fireEvent.click(screen.getByText("status"));
  expect(sent).toEqual(["status"]);
});

it("previews a long message and expands it in place", () => {
  const long: TalkLine = { at: "09:00", speaker: "chief", text: `start ${"word ".repeat(150)}end`, job: "" };
  render(<ChatLines lines={[long]} onSend={() => undefined} />);
  expect(screen.queryByText(/end$/)).toBeNull();
  fireEvent.click(screen.getByText("Show more"));
  expect(screen.getByText(/end$/)).toBeTruthy();
  fireEvent.click(screen.getByText("Show less"));
  expect(screen.queryByText(/end$/)).toBeNull();
});

it("measures long by characters and by lines, and short stays whole", () => {
  expect(preview("short").long).toBe(false);
  expect(preview(Array.from({ length: 8 }, (_, i) => `line ${i}`).join("\n")).long).toBe(true);
});

it("renders bold, lists and links without showing the raw marks", () => {
  render(<Markdown text={"**Done** with [the site](https://example.com)\n- one\n- two"} />);
  expect(screen.getByText("Done").tagName).toBe("STRONG");
  expect(screen.getByText("the site").getAttribute("href")).toBe("https://example.com");
  expect(screen.getAllByRole("listitem")).toHaveLength(2);
  expect(document.body.textContent).not.toContain("**");
});

it("does not turn a script link into a link", () => {
  render(<Markdown text="[click](javascript:alert(1))" />);
  expect(document.querySelector("a")).toBeNull();
});

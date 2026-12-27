import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TYPING_EVERY_MS, onTalkingEvent, resetTalking, typing } from "../../lib/talking";
import { TeamChip } from "./TeamChip";

const RUNNING = { talking: false, paused: false, forced: "", held: [], not_paused: [], text: "Team running" };
const PAUSED = { talking: true, paused: true, forced: "", held: ["Meera"], not_paused: ["Kabir"], text: "Talking mode ON, team paused" };

let sent: unknown[] = [];

beforeEach(() => {
  resetTalking();
  sent = [];
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) => {
    if (init?.body) sent.push(JSON.parse(String(init.body)));
    return new Response(JSON.stringify(RUNNING), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
});
afterEach(() => vi.unstubAllGlobals());

describe("the team chip", () => {
  it("follows the events and says who waits and who is still finishing", async () => {
    render(<TeamChip />);
    expect(await screen.findByText("Running")).toBeInTheDocument();
    act(() => onTalkingEvent(PAUSED));
    expect(screen.getByText("Paused")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /team/i }));
    expect(screen.getByText("Talking mode ON, team paused")).toBeInTheDocument();
    expect(screen.getByText("Waiting: Meera")).toBeInTheDocument();
    expect(screen.getByText("Finishing a step first: Kabir")).toBeInTheDocument();
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Resume team" })));
    expect(sent).toEqual([{ do: "resume" }]);
  });

  it("tells the service about typing at most once in a while", () => {
    typing(1000);
    typing(2000);
    typing(1000 + TYPING_EVERY_MS);
    expect(sent).toEqual([{ do: "typing" }, { do: "typing" }]);
  });
});

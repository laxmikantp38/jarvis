import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ChatLines } from "./Conversation";
import type { TalkLine } from "../lib/types";

vi.mock("../lib/live", () => ({ useLive: () => ({ lastEvent: null }) }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const reply: TalkLine = { id: 41, at: "09:00", speaker: "manager", text: "Here is the post.", job: "j1" };
const mine: TalkLine = { id: 40, at: "08:59", speaker: "you", text: "Plan a post", job: "j1" };

function server() {
  const bodies: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: { method?: string; body?: string }) => {
      if (url === "/api/feedback") bodies.push(JSON.parse(init?.body ?? "{}") as Record<string, unknown>);
      return { ok: true, json: async () => ({ ok: true, message: "Noted." }) };
    }),
  );
  return bodies;
}

it("offers good and poor only under an employee's reply", () => {
  server();
  render(<ChatLines lines={[mine, reply]} onSend={() => undefined} />);
  expect(screen.getAllByLabelText("Good reply")).toHaveLength(1);
  expect(screen.getAllByLabelText("Poor reply")).toHaveLength(1);
});

it("sends a good rating for the stored message", async () => {
  const bodies = server();
  render(<ChatLines lines={[reply]} onSend={() => undefined} />);
  fireEvent.click(screen.getByLabelText("Good reply"));
  await waitFor(() => expect(bodies).toHaveLength(1));
  expect(bodies[0]).toMatchObject({ message_id: 41, rating: "good" });
});

it("asks what was wrong after a poor mark and sends the reason", async () => {
  const bodies = server();
  render(<ChatLines lines={[reply]} onSend={() => undefined} />);
  fireEvent.click(screen.getByLabelText("Poor reply"));
  const input = await screen.findByLabelText("What was wrong");
  expect(bodies[0]).toMatchObject({ message_id: 41, rating: "poor", reason: "" });
  fireEvent.change(input, { target: { value: "no prices on GHUMR creative" } });
  fireEvent.click(screen.getByText("Send"));
  await waitFor(() => expect(bodies).toHaveLength(2));
  expect(bodies[1]).toMatchObject({ rating: "poor", reason: "no prices on GHUMR creative", correction: false });
  await waitFor(() => expect(screen.queryByLabelText("What was wrong")).toBeNull());
});

it("rates a live line that is not stored yet by its job", async () => {
  const bodies = server();
  render(<ChatLines lines={[{ ...reply, id: undefined }]} onSend={() => undefined} />);
  fireEvent.click(screen.getByLabelText("Good reply"));
  await waitFor(() => expect(bodies).toHaveLength(1));
  expect(bodies[0]).toMatchObject({ job_id: "j1", rating: "good" });
});

it("shows the correction rate per employee on the Feedback tab", async () => {
  const { Feedback } = await import("../pages/ai/Feedback");
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({
      ok: true,
      json: async () => ({
        members: [
          {
            member: "manager",
            name: "Meera",
            days_7: { rated: 10, poor: 3, poor_rate: 30 },
            days_30: { rated: 12, poor: 3, poor_rate: 25 },
            reasons: ["no prices on GHUMR creative"],
          },
        ],
      }),
    })),
  );
  render(<Feedback />);
  expect(await screen.findByText("Meera")).toBeTruthy();
  expect(screen.getByText("30% (3 of 10)")).toBeTruthy();
  expect(screen.getByText("no prices on GHUMR creative")).toBeTruthy();
});

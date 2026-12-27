import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Companion } from "./Companion";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const settings = {
  mode: "companion", flirting: true, greetings: false, greet_hours: "09:00-21:00",
  pet_names: ["boss"], playfulness: "medium", voice: "", voices: ["Aoede", "Despina"], default_voice: "Despina",
};

it("saves the mode, pet names and greetings, and asks for a test line", async () => {
  const sent: [string, unknown][] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") sent.push([url, init.body ? JSON.parse(String(init.body)) : null]);
    return new Response(JSON.stringify(settings), { status: 200 });
  }));
  render(<Companion />);
  fireEvent.change(await screen.findByLabelText("Mode"), { target: { value: "quiet" } });
  fireEvent.change(screen.getByLabelText("Pet names"), { target: { value: "boss, chief " } });
  fireEvent.blur(screen.getByLabelText("Pet names"));
  fireEvent.click(screen.getByLabelText("Greet me when I come back after a long break"));
  fireEvent.click(screen.getByText("Say something"));
  await waitFor(() => expect(sent).toEqual([
    ["/api/companion", { mode: "quiet" }],
    ["/api/companion", { pet_names: ["boss", "chief"] }],
    ["/api/companion", { greetings: true }],
    ["/api/companion/say", null],
  ]));
});

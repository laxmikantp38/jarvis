import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { People, type Identity } from "./People";

vi.mock("../../lib/zone", () => ({ useZone: () => "Asia/Kolkata" }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BASE: Identity = {
  statement: "Recognition is a convenience. It never approves anything.",
  locked: false, problem: "", people: [], deleted: 0, roles: ["owner", "guest"], guard_private: false, guard_ready: false,
  microphone: "", recording: false, camera_on: false, voice: { model_installed: false },
  face: { state: "not available", note: "Face recognition cannot tell a person from a photo of them." },
  consent: { version: "v1", voice: "I agree to a voice template.", face: "I agree to a face template." }, enrolment: null,
};
const ASHA = {
  id: "a1", name: "Asha", role: "owner", voice: true, face: false, outdated: false, note: "", last_recognised: null,
  enrolled_at: "2026-12-27T09:00:00+00:00",
  consent: { given_by: "Asha", at: "2026-12-27T09:00:00+00:00", version: "v1", voice: true, face: false },
};
const ENROLLING = {
  name: "Asha", role: "owner", voice: true, face: false, phrases: 1, phrases_needed: 5, seconds: 4.2, seconds_needed: 20,
  faces: 0, faces_needed: 0, say: "Read me aloud.", ready: false,
};

/** Answers every GET with `body`; keeps what was sent; a change waits for `answer`. */
function serve(body: Partial<Identity>, answer: () => Promise<object> = async () => ({ message: "Done." })) {
  const sent: { method: string; url: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method) {
      sent.push({ method: init.method, url, body: JSON.parse(String(init.body)) });
      return new Response(JSON.stringify(await answer()), { status: 200 });
    }
    return new Response(JSON.stringify({ ...BASE, ...body }), { status: 200 });
  }));
  return sent;
}

it("starts only after a name, a role and the ticked consent, and sends that consent", async () => {
  const sent = serve({});
  render(<People />);
  expect(await screen.findByText("Recognition is a convenience. It never approves anything.")).toBeTruthy();
  const start = screen.getByRole("button", { name: "I agree, start" }) as HTMLButtonElement;
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Asha" } });
  fireEvent.change(screen.getByLabelText("Role"), { target: { value: "owner" } });
  expect(start.disabled).toBe(true);
  expect((screen.getByLabelText(/Face \(not available\)/) as HTMLInputElement).disabled).toBe(true);
  fireEvent.click(screen.getByLabelText(/I agree to a voice template/));
  fireEvent.click(start);
  await waitFor(() => expect(sent).toEqual([{
    method: "POST", url: "/api/identity/enrol",
    body: { name: "Asha", role: "owner", consent: { given_by: "Asha", version: "v1", voice: true, face: false } },
  }]));
});

it("shows the recording sign for as long as a phrase is recorded", async () => {
  let finish: (body: object) => void = () => undefined;
  const sent = serve({ enrolment: ENROLLING }, () => new Promise((done) => { finish = done; }));
  render(<People />);
  expect(await screen.findByText("Read me aloud.")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
  expect((screen.getByRole("button", { name: "Finish" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Record" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Recording");
  expect(sent[0].url).toBe("/api/identity/enrol/phrase");
  finish({ message: "Good." });
  await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
});

it("shows the sign when the service says it records, and the camera's", async () => {
  serve({ recording: true, camera_on: true });
  render(<People />);
  expect(await screen.findAllByRole("alert")).toHaveLength(2);
});

it("asks on the page before deleting a person", async () => {
  const sent = serve({ people: [ASHA] });
  render(<People />);
  fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
  expect(sent).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Yes, delete" }));
  await waitFor(() => expect(sent.map((s) => [s.method, s.url])).toEqual([["DELETE", "/api/identity/people/a1"]]));
});

it("says who the test sounded like, or that it is unknown", async () => {
  let answer: object = { status: "recognised", name: "Asha", role: "owner", confidence: "high" };
  serve({ people: [ASHA] }, async () => answer);
  render(<People />);
  fireEvent.click(await screen.findByRole("button", { name: "Test: who am I?" }));
  expect(await screen.findByText("Sounds like Asha (owner), high confidence.")).toBeTruthy();
  answer = { status: "unknown" };
  fireEvent.click(screen.getByRole("button", { name: "Test: who am I?" }));
  expect(await screen.findByText("Unknown speaker.")).toBeTruthy();
});

it("a locked store offers only to start over", async () => {
  const sent = serve({ locked: true, problem: "The profiles are locked." });
  render(<People />);
  expect(await screen.findByText("The profiles are locked.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "I agree, start" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Delete everyone" }));
  fireEvent.click(screen.getByRole("button", { name: "Yes, delete everyone" }));
  await waitFor(() => expect(sent[0]).toEqual({ method: "DELETE", url: "/api/identity", body: { confirm: "delete all" } }));
});

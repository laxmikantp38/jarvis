import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import fixture from "../fixtures/overview.json";
import { Shell } from "../app/Shell";
import { LiveProvider } from "../lib/live";
import { UNKNOWN, setVoiceLive } from "../lib/useHandsFree";
import { PORTRAITS, artOf, cabinKeys, poseOf } from "../lib/office";
import { Office } from "./Office";
import { places } from "./office/MeetingRoom";
import { OFFICES, fit } from "./office/seats";

class Quiet {
  readyState = 1;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: (() => void) | null = null;
  addEventListener() {}
  close() {}
}

const card = (key: string, state: string, current: unknown = null) => {
  const base = fixture.team.find((m) => m.key === key)!;
  return { ...base, photo: "", state, workspaces: [], current, done: 0, failed: 0, open: 0, success_rate: null, tokens_today: 0, cost_today: 0 };
};
const job = (status: string, title: string) => ({ id: "j1", title, status, open: true, steps: 3, step_budget: 10 });

beforeEach(() => {
  localStorage.clear();
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.stubGlobal("EventSource", Quiet);
  vi.stubGlobal("fetch", vi.fn(async (url: string) => ({
    ok: true,
    json: async () =>
      url.includes("/api/overview") ? fixture
        : url.includes("/api/events") ? { types: ["task.created"] }
        : url.includes("/api/team/") ? { ...card("manager", "waiting on you", job("waiting_approval", "Post the saree reel")), brief: "", tools: [], models: [], history: [], log: [], stopped: [] }
        : url.includes("/api/team") ? { online: true, members: [
          card("engineer", "working", job("in_progress", "Build the wishlist")),
          card("manager", "waiting on you", job("waiting_approval", "Post the saree reel")),
        ] }
        : url.includes("/api/projects") ? { projects: [] } : {},
  })));
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const shown = () => render(
  <MemoryRouter initialEntries={["/office"]}><LiveProvider><Shell><Office /></Shell></LiveProvider></MemoryRouter>,
);

// --- the state -> pose mapping ------------------------------------------------------------------

it("maps every real status to one pose", () => {
  expect(poseOf({ state: "idle" })).toBe("idle");
  expect(poseOf({ state: "working", jobStatus: "in_progress" })).toBe("working");
  expect(poseOf({ state: "thinking", jobStatus: "planning" })).toBe("thinking");
  expect(poseOf({ state: "waiting on you", jobStatus: "waiting_approval" })).toBe("waiting");
  expect(poseOf({ state: "working", jobStatus: "waiting_input" })).toBe("waiting");
  expect(poseOf({ state: "idle", flash: "completed" })).toBe("completed");
  expect(poseOf({ state: "blocked" })).toBe("error");
  expect(poseOf({ state: "idle", jobStatus: "failed" })).toBe("error");
});

it("lets a failure outrank waiting and working, and waiting outrank a finished flash", () => {
  expect(poseOf({ state: "working", jobStatus: "in_progress", flash: "failed" })).toBe("error");
  expect(poseOf({ state: "waiting on you", flash: "completed" })).toBe("waiting");
  expect(poseOf({ state: "working", flash: "completed" })).toBe("completed");
});

it("gives a cabin to the four employees only, in the boards' order", () => {
  expect(cabinKeys(["chief", "producer", "qa", "engineer", "manager", "analyst"])).toEqual(["engineer", "qa", "manager", "producer"]);
});

it("seats the assistant at her desk first, beside the four cabins", () => {
  expect(cabinKeys(["chief", "assistant", "engineer", "qa", "manager", "producer"])).toEqual(["assistant", "engineer", "qa", "manager", "producer"]);
  expect(artOf("office", "assistant")).toBe(`/assets/studio/design/office-assistant.webp?v=${PORTRAITS}`);
  expect(artOf("team", "qa")).toBe(`/assets/studio/design/team-qa.webp?v=${PORTRAITS}`);
});

it("gives the growth officer a cabin of his own, only when he is on the roster", () => {
  expect(cabinKeys(["chief", "assistant", "engineer", "qa", "manager", "producer", "growth"])).toEqual(["assistant", "engineer", "qa", "manager", "producer", "growth"]);
  expect(cabinKeys(["chief", "growth"])).toEqual(["growth"]);
  expect(cabinKeys(["chief", "engineer"])).not.toContain("growth");
  expect(artOf("team", "growth")).toBe(`/assets/studio/design/team-growth.webp?v=${PORTRAITS}`);
  expect(artOf("office", "growth")).toBe(`/assets/studio/design/office-growth.webp?v=${PORTRAITS}`);
});

it("seats Zara in her own cabin, at work when her job runs", async () => {
  const kabir = { key: "growth", name: "Zara", title: "Chief Growth Officer", colour: "#35d0c0", initials: "K", state: "working", doing: "", job: "", today: 0 };
  const seven = { ...fixture, team: [...fixture.team, kabir] };
  vi.stubGlobal("fetch", vi.fn(async (url: string) => ({
    ok: true,
    json: async () => url.includes("/api/overview") ? seven : url.includes("/api/events") ? { types: ["task.created"] } : url.includes("/api/projects") ? { projects: [] } : url.includes("/api/team/") ? { ...kabir, photo: "", workspaces: [], current: null, done: 0, failed: 0, open: 0, success_rate: null, tokens_today: 0, cost_today: 0, brief: "", tools: [], models: [], history: [], log: [], stopped: [] } : url.includes("/api/team") ? { online: true, members: [] } : {},
  })));
  shown();
  expect((await screen.findByTestId("plate-growth")).textContent).toContain("Zara");
  await waitFor(() => expect(document.querySelector("[data-figure-of=growth]")?.getAttribute("data-mood")).toBe("busy"));
  expect(document.querySelector("[data-figure-of=qa]")?.getAttribute("data-mood")).toBe("relaxed");
  expect(document.querySelector("[data-figure-of=owner]")).toBeTruthy();
  expect(screen.getByRole("button", { name: /Open Zara, Chief Growth Officer/ })).toBeTruthy();
});

it("shows no growth cabin when he is not on the roster", async () => {
  shown();
  await screen.findByTestId("plate-owner");
  expect(document.querySelector("[data-figure-of=growth]")).toBeNull();
});

// --- the page -----------------------------------------------------------------------------------

it("opens on this computer's own design, with the company's name, live cards and a seat per person", async () => {
  shown();
  expect((await screen.findByTestId("office")).dataset.office).toBe("windows");
  await waitFor(() => expect(screen.getByTestId("company-sign").textContent).toBe("ΛCMEWorks"));
  expect(screen.getByRole("heading", { level: 1 }).textContent).toContain(fixture.name.toUpperCase());
  await waitFor(() => expect(screen.getByTestId("plate-manager").textContent).toContain("Post the saree reel"));
  await waitFor(() => expect(screen.getByTestId("plate-engineer").textContent).toContain("Build the wishlist"));
  expect(screen.getByTestId("plate-owner").textContent).toContain("CEO & Founder");
}, 15000);

it("the other kind of computer has the wall of cabins instead", async () => {
  const mac = { ...fixture, system: "mac" };
  const base = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => url.includes("/api/overview") ? { ok: true, json: async () => mac } : base(url)));
  shown();
  await waitFor(() => expect(screen.getByTestId("office").dataset.office).toBe("mac"));
  expect((await screen.findByTestId("plate-qa")).textContent).toContain("QA Manager");
  expect(screen.getByRole("link", { name: "Meeting Room" })).toBeTruthy();
});

it("each control does one real thing", async () => {
  const base = globalThis.fetch;
  const calls = vi.fn(async (url: string, _init?: RequestInit) => base(url));
  vi.stubGlobal("fetch", calls);
  shown();
  const bar = within(await screen.findByRole("group", { name: "Office controls" }));
  fireEvent.click(bar.getByRole("button", { name: "Pause the team" }));
  await waitFor(() => expect(calls.mock.calls.some(([url, init]) => url === "/api/talking" && init?.body === '{"do":"pause"}')).toBe(true));
  const ask = vi.spyOn(window, "confirm").mockReturnValue(false);
  fireEvent.click(bar.getByRole("button", { name: "Shut down" }));
  expect(ask).toHaveBeenCalledTimes(1);
  expect(calls.mock.calls.some(([url]) => url === "/api/system/quit")).toBe(false); // nothing without a yes
  vi.spyOn(window, "close").mockImplementation(() => {});
  ask.mockReturnValue(true);
  fireEvent.click(bar.getByRole("button", { name: "Shut down" }));
  await waitFor(() => expect(calls.mock.calls.some(([url]) => url === "/api/system/quit")).toBe(true));
  fireEvent.click(bar.getByRole("button", { name: "More controls" }));
  fireEvent.click(screen.getByRole("link", { name: "Live operations" }));
  expect(await screen.findByRole("dialog", { name: "Live operations" })).toBeTruthy();
});

it("fits any window without cutting anybody off", () => {
  for (const [office, left, right] of [[OFFICES.windows, 47, 2040], [OFFICES.mac, 19, 2029]] as const) {
    for (const [w, h] of [[1600, 870], [1920, 1010], [1280, 900], [2560, 1300], [1440, 1400]]) {
      const { scale, shown: seen } = fit(office, w, h);
      expect((2048 - seen) / 2).toBeLessThanOrEqual(left);
      expect((2048 + seen) / 2).toBeGreaterThanOrEqual(right);
      expect((office.bottom - office.from) * scale).toBeLessThanOrEqual(h + 1);
    }
  }
});

it("selects the employee from a cabin and shows their details in a window that Escape closes", async () => {
  shown();
  fireEvent.click(await screen.findByRole("button", { name: /^Open Meera Kapoor/ }));
  await waitFor(() => expect(screen.getByRole("region", { name: /Meera Kapoor details/ })).toBeTruthy());
  expect(screen.getByText("+ Assign Task")).toBeTruthy();
  expect(screen.getByText("Pause")).toBeTruthy();
  expect(screen.getByRole("dialog", { name: /Meera Kapoor/ })).toBeTruthy();
  fireEvent.keyDown(window, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("opens nobody's details by itself, and a click beside the window closes it", async () => {
  shown();
  fireEvent.click(await screen.findByRole("button", { name: /Open Kiara Malhotra/ }));
  expect(screen.getByRole("dialog", { name: /Kiara Malhotra/ })).toBeTruthy();
  fireEvent.click(screen.getByTestId("modal-backdrop"));
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("names the camera on its small picture while it is on", async () => {
  const base = globalThis.fetch as unknown as (url: string) => Promise<unknown>;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => url.includes("/camera/picture") ? { ok: true, status: 204 }
    : url.includes("/identity/camera") ? { ok: true, status: 200, json: async () => ({ on: true, wanted: true, problem: "", id: "CAM-02" }) } : base(url)));
  shown();
  expect((await screen.findByTestId("office-camera")).textContent).toContain("CAM-02");
});

it("opens the camera large in the middle, and says plainly when there is none", async () => {
  const base = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => url.includes("/identity/camera") ? { ok: true, status: 200, json: async () => ({ on: false, wanted: true, problem: "No camera was found." }) } : base(url)));
  shown();
  const bar = within(await screen.findByRole("group", { name: "Office controls" }));
  expect(screen.queryByTestId("office-camera")).toBeNull();
  fireEvent.click(bar.getByRole("button", { name: "Camera" }));
  const large = screen.getByRole("dialog", { name: "Live camera" });
  await waitFor(() => expect(large.textContent).toContain("No camera was found."));
  expect(large.style.width).toBe("80vw");
  expect(large.style.height).toBe("80vh");
  expect(large.textContent).toContain("Turn camera off");
});

it("gives the assistant her own cabin, with her live state, when six are on the team", async () => {
  const mona = { key: "assistant", name: "Mona", title: "Personal Assistant", colour: "#ff8fc8", initials: "M", state: "working", doing: "", job: "", today: 0 };
  const six = { ...fixture, team: [fixture.team[0], mona, ...fixture.team.slice(1)] };
  vi.stubGlobal("fetch", vi.fn(async (url: string) => ({
    ok: true,
    json: async () =>
      url.includes("/api/overview") ? six
        : url.includes("/api/events") ? { types: ["task.created"] }
        : url.includes("/api/team/") ? { ...mona, photo: "", workspaces: [], current: job("in_progress", "Remind sir at 17:00"), done: 0, failed: 0, open: 1, success_rate: null, tokens_today: 0, cost_today: 0, brief: "", tools: [], models: [], history: [], log: [], stopped: [] }
        : url.includes("/api/team") ? { online: true, members: [{ ...mona, photo: "", workspaces: ["personal"], current: job("in_progress", "Remind sir at 17:00"), done: 0, failed: 0, open: 1, success_rate: null, tokens_today: 0, cost_today: 0 }] }
        : url.includes("/api/projects") ? { projects: [] } : {},
  })));
  shown();
  const plate = await screen.findByTestId("plate-assistant");
  expect(plate.textContent).toContain("Mona");
  await waitFor(() => expect(plate.textContent).toContain("Remind sir at 17:00"));
  expect(plate.textContent).toContain("Working");
  expect(plate.querySelector("img")).toBeNull();
  expect(screen.queryByText("Meeting Room")).toBeNull();
  expect(screen.getByRole("button", { name: /Open Mona, Personal Assistant/ })).toBeTruthy();
  expect(screen.getAllByTestId(/^plate-/)).toHaveLength(six.team.length); // the owner has a seat, the chief of staff is the voice itself
});

const mona = { key: "assistant", name: "Mona Kapoor", title: "Personal Assistant", colour: "#ff8fc8", initials: "M", state: "idle", doing: "", job: "", today: 0 };

it("shows her speaking when the voice gives her first name", async () => {
  const base = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => url.includes("/api/overview")
    ? { ok: true, status: 200, json: async () => ({ ...fixture, team: [...fixture.team, mona] }) }
    : url.includes("/api/voice/live")
      ? { ok: true, status: 200, json: async () => ({ state: "speaking", phase: "responding", muted: false, member: "Mona", mic_ok: true, enabled: true, level: 0.6, text: "" }) }
      : base(url, init)));
  shown();
  await waitFor(() => expect(document.querySelector('[data-figure-of="assistant"]')?.getAttribute("data-mood")).toBe("talking"));
  expect(document.querySelector('[data-figure-of="assistant"] [data-life="mouth"]')).toBeTruthy();
  expect(document.querySelector(".office-camera")?.getAttribute("data-near")).toBe("true"); // the camera goes closer
  expect(screen.getByTestId("plate-assistant").textContent).toContain("Mona is speaking");
  expect(document.querySelector('[data-figure-of="owner"] [data-life="mouth"]')).toBeNull();
});

// --- the meeting --------------------------------------------------------------------------------

it("a meeting fills the screen with everybody, and both ways out work", async () => {
  const base = globalThis.fetch;
  const started = new Date().toISOString();
  const calls = vi.fn(async (url: string, _init?: RequestInit) => url.includes("/api/meeting")
    ? { ok: true, status: 200, json: async () => ({ meeting: { id: "m1", topic: "Daily plan", attendees: ["engineer", "qa", "manager", "producer"], started_at: started, minutes_at: null, ends_at: started } }) }
    : base(url));
  vi.stubGlobal("fetch", calls);
  shown();
  const room = within(await screen.findByTestId("meeting-room"));
  expect(room.getByRole("heading", { level: 2 }).textContent).toContain("Daily plan");
  for (const key of ["owner", "engineer", "qa", "manager", "producer"]) expect(room.getByTestId(`seat-${key}`)).toBeTruthy();
  fireEvent.click(room.getByRole("button", { name: "Back to cabins" }));
  await waitFor(() => expect(screen.queryByTestId("meeting-room")).toBeNull());
  fireEvent.click(screen.getByRole("button", { name: "More controls" }));
  fireEvent.click(screen.getByRole("link", { name: "Meeting room" }));
  fireEvent.click(within(await screen.findByTestId("meeting-room")).getByRole("button", { name: "End meeting" }));
  await waitFor(() => expect(calls.mock.calls.some(([url, init]) => url.includes("/api/meeting") && !!init?.method && init.method !== "GET")).toBe(true));
});

it("seats the owner in the far row and nobody twice", () => {
  const people = ["owner", "assistant", "engineer", "growth", "manager", "qa", "producer"].map((key) => ({ key, name: key, title: key })) as unknown as Parameters<typeof places>[0];
  const seats = places(people);
  const far = seats.filter((s) => s.table === seats[0].table).map((s) => s.who.key);
  expect(new Set(seats.map((s) => s.who.key)).size).toBe(7);
  expect(far).toContain("owner");
  expect(far.indexOf("owner")).toBeGreaterThan(0);
  expect(far.indexOf("owner")).toBeLessThan(far.length - 1);
});

it("the assistant's globe is in the room with its name, and a click opens the message bar", async () => {
  shown();
  const globe = await screen.findByTestId("hologram");
  expect(globe.textContent).toContain(fixture.name.toUpperCase());
  expect(within(await screen.findByRole("group", { name: "Office controls" })).getByRole("button", { name: "Message the team" })).toBeTruthy();
  expect(document.querySelector("[data-life=typing]")).toBeTruthy(); // the one with a running job types
  expect(screen.getByTestId("plate-owner").textContent).not.toContain("Idle");
});

it("the boards on the wall show the shop's real numbers, or say there are none", async () => {
  const base = globalThis.fetch;
  const weekly = { available: true, period: { from: "2026-12-21", to: "2026-12-27" }, metrics: { revenue: "Rs 1,280.00", "orders.counted": "3" }, web: { conversion: { pct: "0.18%" } } };
  vi.stubGlobal("fetch", vi.fn(async (url: string) => url.includes("/api/growth")
    ? { ok: true, status: 200, json: async () => ({ ok: true, weekly, budget: { spent: "Rs 0.00" }, days: [{ day: "2026-12-26", revenue: "Rs 1,280.00" }] }) } : base(url)));
  shown();
  const board = await screen.findByRole("button", { name: /Business overview/ });
  await waitFor(() => expect(board.textContent).toContain("₹1,280"));
  for (const said of ["Orders3", "Conversion0.18%", "Marketing₹0"]) expect(board.textContent).toContain(said);
  expect(screen.getByRole("region", { name: "Mission Hub" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Meeting room" })).toBeTruthy();
});

it("has the two in front face the room, and turn to each other only while they talk", async () => {
  const base = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => url.includes("/api/overview")
    ? { ok: true, status: 200, json: async () => ({ ...fixture, team: [...fixture.team, mona] }) } : base(url, init)));
  shown();
  await screen.findByTestId("plate-assistant");
  const desk = await screen.findByTestId("front-desk");
  const pose = (change: Partial<typeof UNKNOWN>) => {
    act(() => setVoiceLive({ ...UNKNOWN, ...change }));
    return desk.getAttribute("data-pose");
  };
  expect(pose({})).toBe("front");
  expect(pose({ state: "listening", phase: "listening", member: "Mona" })).toBe("listen");
  expect(screen.getByTestId("close-up").textContent).toBe("Mona is listening");
  expect(pose({ state: "speaking", phase: "responding", member: "Mona" })).toBe("answer");
  expect(screen.getByTestId("close-up").textContent).toBe("Mona is speaking"); // her face, close up, only in a talk with her
  expect(screen.getByTestId("close-up").querySelectorAll('[data-angle][data-on="true"]')).toHaveLength(1);
  expect(pose({ state: "listening", phase: "follow_up", member: "Mona" })).toBe("listen");
  expect(pose({ state: "speaking", phase: "responding", member: "Kiara" })).toBe("front");
  await waitFor(() => expect(screen.queryByTestId("close-up")).toBeNull());
  expect(pose({})).toBe("front");
});

it("shows the owner speaking while they are heard", async () => {
  shown();
  await screen.findByTestId("plate-owner");
  act(() => setVoiceLive({ state: "listening", phase: "listening", muted: false, member: "Mona", mic_ok: true, enabled: true, level: 0, text: "" }));
  expect(screen.getByTestId("plate-owner").textContent).toContain("You are speaking");
  expect(document.querySelector(".office-camera")?.getAttribute("data-near")).toBe("true");
  act(() => setVoiceLive(UNKNOWN));
  expect(screen.getByTestId("plate-owner").textContent).not.toContain("speaking");
});

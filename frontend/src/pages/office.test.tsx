import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import fixture from "../fixtures/overview.json";
import { LiveProvider } from "../lib/live";
import { PORTRAITS, artOf, cabinKeys, poseOf } from "../lib/office";
import { Office } from "./Office";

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
  <MemoryRouter><LiveProvider><Office /></LiveProvider></MemoryRouter>,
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

it("seats Kabir in his own cabin, at work when his job runs", async () => {
  const kabir = { key: "growth", name: "Kabir", title: "Chief Growth Officer", colour: "#35d0c0", initials: "K", state: "working", doing: "", job: "", today: 0 };
  const seven = { ...fixture, team: [...fixture.team, kabir] };
  vi.stubGlobal("fetch", vi.fn(async (url: string) => ({
    ok: true,
    json: async () => url.includes("/api/overview") ? seven : url.includes("/api/events") ? { types: ["task.created"] } : url.includes("/api/projects") ? { projects: [] } : url.includes("/api/team/") ? { ...kabir, photo: "", workspaces: [], current: null, done: 0, failed: 0, open: 0, success_rate: null, tokens_today: 0, cost_today: 0, brief: "", tools: [], models: [], history: [], log: [], stopped: [] } : url.includes("/api/team") ? { online: true, members: [] } : {},
  })));
  shown();
  expect((await screen.findByTestId("plate-growth")).textContent).toContain("Kabir");
  await waitFor(() => expect(document.querySelector("[data-figure-of=growth]")?.getAttribute("data-mood")).toBe("busy"));
  expect(document.querySelector("[data-figure-of=qa]")?.getAttribute("data-mood")).toBe("relaxed");
  expect(document.querySelector("[data-figure-of=owner]")).toBeTruthy();
  expect(screen.getByRole("button", { name: /Kabir, Chief Growth Officer, Working/ })).toBeTruthy();
});

it("shows no growth cabin when he is not on the roster", async () => {
  shown();
  await screen.findByTestId("office-picture");
  expect(document.querySelector("[data-figure-of=growth]")).toBeNull();
});

// --- the page -----------------------------------------------------------------------------------

it("opens on the design picture with live status bars and a hit area per cabin", async () => {
  shown();
  await waitFor(() => expect(screen.getByTestId("office-picture")).toBeTruthy());
  expect(screen.getByTestId("label-core").textContent).toBe(fixture.name.toUpperCase());
  await waitFor(() => expect(screen.getByRole("button", { name: /Meera Kapoor.*Needs approval/ })).toBeTruthy());
  expect(screen.getByRole("button", { name: /Dev Malhotra.*Working/ })).toBeTruthy();
  await waitFor(() => expect(screen.getAllByText("Build the wishlist").length).toBeGreaterThan(0));
  expect(screen.getByText("WAITING")).toBeTruthy();
}, 15000);

it("selects the employee from a cabin and shows their details in a window that Escape closes", async () => {
  shown();
  fireEvent.click(await screen.findByRole("button", { name: /^Meera Kapoor/ }));
  await waitFor(() => expect(screen.getByRole("region", { name: /Meera Kapoor details/ })).toBeTruthy());
  expect(screen.getByText("+ Assign Task")).toBeTruthy();
  expect(screen.getByText("Pause")).toBeTruthy();
  expect(screen.getByRole("dialog", { name: /Meera Kapoor/ })).toBeTruthy();
  fireEvent.keyDown(window, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("opens nobody's details by itself, and the rail opens them too", async () => {
  shown();
  fireEvent.click(await screen.findByRole("button", { name: /Open Dev Malhotra/ }));
  expect(screen.getByRole("dialog", { name: /Dev Malhotra/ })).toBeTruthy();
  fireEvent.click(screen.getByTestId("modal-backdrop"));
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("shows the camera at the top centre and large on a click, and says plainly when there is none", async () => {
  const base = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => url.includes("/identity/camera") ? { ok: true, status: 200, json: async () => ({ on: false, wanted: true, problem: "No camera was found." }) } : base(url)));
  shown();
  const small = await screen.findByTestId("office-camera");
  await waitFor(() => expect(small.textContent).toContain("No camera connected"));
  fireEvent.click(small);
  const large = screen.getByRole("dialog", { name: "Live camera" });
  expect(large.style.width).toBe("60vw");
  expect(large.style.height).toBe("60vh");
  expect(large.textContent).toContain("No camera was found.");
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
  expect(plate.textContent).toContain("Personal Assistant");
  await waitFor(() => expect(plate.textContent).toContain("Remind sir at 17:00"));
  expect(plate.textContent).toContain("WORKING");
  expect(plate.querySelector("img")).toBeNull();
  expect(screen.getByTestId("sign-owner").textContent).toBe("Owner's Cabin");
  expect(screen.queryByText("Meeting Room")).toBeNull();
  expect(screen.getByRole("button", { name: /Mona, Personal Assistant, Working/ })).toBeTruthy();
  expect(screen.getByRole("list", { name: "Employees" }).querySelectorAll("li")).toHaveLength(5);
});

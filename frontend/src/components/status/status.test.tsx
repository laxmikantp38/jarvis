import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { onVoiceEvent, resetVoiceLive } from "../../lib/useHandsFree";
import { MachineMeter } from "../MachineMeter";
import { CameraChip } from "./CameraChip";
import { EmergencyStop } from "./EmergencyStop";
import { StatusGroup } from "./StatusGroup";

vi.mock("../../lib/live", () => ({ useLive: () => ({ overview: { name: "Chief Name", online: true, machine: {} }, connected: true, error: "", checks: [] }) }));

const answer = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });
const SERVED: Record<string, unknown> = {
  "/api/system/role": { role: "standby", setting: "auto", computer: "desk" },
  "/api/system/power": { state: "on", since: null, running: 0 },
  "/api/computer/indicator": { enabled: true, held: "", running: [] },
  "/api/identity/camera": { on: false },
};
const LISTENING = { state: "listening", muted: false, mic_ok: true, enabled: true, phase: "idle" };

function serve(table: Record<string, unknown> = SERVED) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (url, init) => {
    if (init?.method === "POST") return answer(String(url) === "/api/voice/live" ? { ...LISTENING, state: "muted", muted: true } : { ok: true, message: "Emergency stop: paused everything." });
    return answer(table[String(url)] ?? {});
  });
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  resetVoiceLive();
});

it("shows computer, system, mic, camera, control and the stop, each in words", async () => {
  serve({ ...SERVED, "/api/voice/live": LISTENING });
  render(<MemoryRouter><StatusGroup /></MemoryRouter>);
  const text = () => screen.getByTestId("status-group").textContent;
  await waitFor(() => expect(text()).toBe("ComputerStandbySystemOnTeamUnknownMicWaitingCameraOffControlReadyEmergencyStop"));
});

it("stops everything on one press: no question, the voice muted, turning on left to him", async () => {
  const confirm = vi.spyOn(window, "confirm");
  const fetched = serve();
  act(() => onVoiceEvent(LISTENING));
  render(<EmergencyStop />);
  fireEvent.click(screen.getByRole("button", { name: "Emergency stop" }));
  await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Turning on again is separate"));
  expect(confirm).not.toHaveBeenCalled();
  const posts = fetched.mock.calls.map(([url, init]) => [url, JSON.parse(String((init as RequestInit).body))]);
  expect(posts).toEqual(expect.arrayContaining([["/api/system/stop", { confirm: true }], ["/api/voice/live", { muted: true }]]));
  expect(posts).toHaveLength(2);
});

it("says unknown, never NaN or a false off, when a value is missing", async () => {
  serve({});
  const { container } = render(<MemoryRouter><CameraChip /><MachineMeter /></MemoryRouter>);
  await waitFor(() => expect(screen.getByTestId("camera-status").textContent).toBe("CameraUnknown"));
  expect(screen.getByTestId("machine-meter").textContent).toBe("CPUn/aRAMn/aDiskn/a");
  expect(container.textContent).not.toContain("NaN");
});

it("turns the camera off from its chip, and says when none is connected", async () => {
  const fetched = serve({ "/api/identity/camera": { on: true, wanted: true, problem: "" } });
  render(<MemoryRouter><CameraChip /></MemoryRouter>);
  await waitFor(() => expect(screen.getByTestId("camera-status").textContent).toBe("CameraOn"));
  fireEvent.click(screen.getByTestId("camera-status"));
  fireEvent.click(screen.getByRole("button", { name: "Turn camera off" }));
  await waitFor(() => expect(fetched.mock.calls.some(([, init]) => init?.method === "POST")).toBe(true));
  const post = fetched.mock.calls.find(([, init]) => init?.method === "POST")!;
  expect(post[0]).toBe("/api/identity/camera");
  expect(JSON.parse(String((post[1] as RequestInit).body))).toEqual({ on: false });
  cleanup();

  serve({ "/api/identity/camera": { on: false, wanted: true, problem: "No camera was found." } });
  render(<MemoryRouter><CameraChip /></MemoryRouter>);
  await waitFor(() => expect(screen.getByTestId("camera-status").textContent).toBe("CameraMissing"));
});

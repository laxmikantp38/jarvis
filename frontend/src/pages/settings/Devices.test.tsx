import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Devices, type DevicesView } from "./Devices";

vi.mock("../../lib/zone", () => ({ useZone: () => "Asia/Kolkata" }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BASE: DevicesView = {
  enabled: true, role: "active", problem: "", main: "", pairing: null, devices: [], recent: [],
  here: { name: "Home PC", aliases: ["home"], host: "HOME-1", os: "windows", capabilities: ["Screenshot"], fingerprint: "aaaa bbbb cccc dddd" },
  listener: { on: false, address: "", port: 8431 },
};
const MAC = {
  id: "m1", name: "Studio", aliases: ["mac"], host: "studio", os: "mac", capabilities: ["Music and video"], online: false as boolean | null,
  last_seen: "2026-12-27T16:10:00+00:00", paired_at: "2026-12-27T09:00:00+00:00", fingerprint: "1111 2222 3333 4444",
};

/** Answers every GET with `view()`; keeps what was sent; each change gets `answer`. */
function serve(view: () => Partial<DevicesView>, answer: object = { message: "Saved." }, status = 200) {
  const sent: { method: string; url: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method) {
      sent.push({ method: init.method, url, body: JSON.parse(String(init.body)) });
      return new Response(JSON.stringify(answer), { status });
    }
    return new Response(JSON.stringify({ ...BASE, ...view() }), { status: 200 });
  }));
  return sent;
}

it("shows how to turn it on, and offers nothing else, while it is off", async () => {
  serve(() => ({ enabled: false }));
  render(<Devices />);
  expect(await screen.findByText(/\[devices\] enabled = true/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Add a computer" })).toBeNull();
});

it("shows the code, the address and the key only while the code works", async () => {
  let pairing: DevicesView["pairing"] = null;
  const sent = serve(() => ({ pairing }), { ok: true, message: "Enter it.", code: "ABCD2345", address: "100.64.0.5:8431", fingerprint: "9999 8888 7777 6666" });
  render(<Devices />);
  const add = await screen.findByRole("button", { name: "Add a computer" });
  pairing = { seconds: 290, tries: 5 };
  fireEvent.click(add);
  expect(await screen.findByText("ABCD-2345")).toBeTruthy();
  expect(screen.getByText("100.64.0.5:8431")).toBeTruthy();
  expect(screen.getByText("9999 8888 7777 6666")).toBeTruthy();
  pairing = null;
  fireEvent.click(screen.getByRole("button", { name: "Cancel the code" }));
  await waitFor(() => expect(screen.queryByText("ABCD-2345")).toBeNull());
  expect(sent.map((s) => s.url)).toEqual(["/api/devices/pair", "/api/devices/pair/cancel"]);
});

it("joins from a standby computer with the address and the code", async () => {
  const sent = serve(() => ({ role: "standby" }), { ok: true, message: "Paired with Office." });
  render(<Devices />);
  const pair = (await screen.findByRole("button", { name: "Pair" })) as HTMLButtonElement;
  expect(pair.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Address"), { target: { value: "100.64.0.5:8431" } });
  fireEvent.change(screen.getByLabelText("Code"), { target: { value: "abcd-2345" } });
  fireEvent.click(pair);
  expect(await screen.findByText("Paired with Office.")).toBeTruthy();
  expect(sent).toEqual([{ method: "POST", url: "/api/devices/join", body: { address: "100.64.0.5:8431", code: "abcd-2345" } }]);
  expect(screen.queryByRole("button", { name: "Add a computer" })).toBeNull();
});

it("shows a computer that is offline, renames it, and removes it only after a second press", async () => {
  const sent = serve(() => ({ devices: [MAC], listener: { on: true, address: "100.64.0.5", port: 8431 } }));
  render(<Devices />);
  expect(await screen.findByText("offline, last seen 27 Dec, 21:40")).toBeTruthy();
  const others = within(screen.getByRole("region", { name: "Other computers" }));
  fireEvent.click(others.getByRole("button", { name: "Change names" }));
  fireEvent.change(screen.getByLabelText("Other names of Studio"), { target: { value: "mac, my studio ," } });
  fireEvent.click(screen.getByRole("button", { name: "Save names" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]).toEqual({ method: "POST", url: "/api/devices/m1/names", body: { name: "Studio", aliases: ["mac", "my studio"] } });
  fireEvent.click(others.getByRole("button", { name: "Remove" }));
  expect(sent).toHaveLength(1);
  fireEvent.click(others.getByRole("button", { name: "Yes, remove" }));
  await waitFor(() => expect(sent[1]).toMatchObject({ method: "DELETE", url: "/api/devices/m1" }));
});

it("says why the others cannot connect, and what was refused", async () => {
  serve(() => ({
    problem: "Tailscale is not connected on this computer.", devices: [{ ...MAC, online: null }],
    recent: [{ at: "2026-12-27T16:10:00+00:00", computer: "Studio", tool: "desktop.open", status: "unverified", evidence: "no window yet" }],
  }), { detail: "At most 10 computers can be paired." }, 409);
  render(<Devices />);
  expect((await screen.findByRole("alert")).textContent).toContain("Tailscale is not connected");
  expect(screen.getByText("no window yet")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Add a computer" }));
  expect((await screen.findByRole("status")).textContent).toContain("At most 10");
});

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RoleSwitch } from "./RoleSwitch";

function serve(role: string) {
  const fetch = vi.fn(async (_url: string, init?: RequestInit) => {
    const body = init?.method === "POST" ? { ok: true, message: "Taking over." } : { role, setting: "auto", computer: "desk" };
    return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("RoleSwitch", () => {
  it("says it is the main computer, with nothing to take over", async () => {
    serve("active");
    render(<RoleSwitch />);
    fireEvent.click(await screen.findByRole("button", { name: "Computer: main computer" }));
    expect(screen.getByText("Main computer")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Make this the main computer" })).toBeNull();
  });

  it("asks before taking over from standby, and says each computer keeps its own data", async () => {
    const fetch = serve("standby");
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
    render(<RoleSwitch />);
    const chip = await screen.findByRole("button", { name: "Computer: standby" });
    const press = () => {
      fireEvent.click(chip);
      fireEvent.click(screen.getByRole("button", { name: "Make this the main computer" }));
    };
    const posts = () => fetch.mock.calls.filter(([, init]) => init?.method === "POST");
    press();
    expect(posts()).toHaveLength(0);
    expect(String(confirm.mock.calls[0][0])).toContain("its own database");
    press();
    await waitFor(() => expect(posts()).toHaveLength(1));
    expect(String(posts()[0][0])).toContain("/api/system/role/take-over");
  });
});

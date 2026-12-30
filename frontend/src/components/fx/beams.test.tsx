import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import type { LiveEvent } from "../../lib/types";
import { LIFE } from "../../pages/office/life";
import { OFFICES, PEOPLE } from "../../pages/office/seats";
import { tiltTarget, MAX_TILT, MAX_TURN } from "../../pages/office/tilt";
import { Beams, beamFor } from "./Beams";

const event = (type: string, member: string) => ({ id: 1, type, member, at: "" }) as unknown as LiveEvent;

it("draws a line of light only for a real hand-off", () => {
  expect(beamFor(event("task.assigned", "qa"))).toEqual({ kind: "assign", key: "qa" });
  expect(beamFor(event("agent.completed", "qa"))).toEqual({ kind: "report", key: "qa" });
  expect(beamFor(event("agent.completed", "chief"))).toBeNull();
  expect(beamFor(event("task.created", "qa"))).toBeNull();
  expect(beamFor(null)).toBeNull();
});

it("runs from the globe to who is given work, and from who finished to the owner", () => {
  const { container } = render(<Beams core={[1, 2]} owner={[9, 9]} place={(key) => (key === "qa" ? [500, 600] : null)}
    beams={[{ id: 1, kind: "assign", key: "qa" }, { id: 2, kind: "report", key: "qa" }, { id: 3, kind: "assign", key: "nobody" }]} />);
  const paths = [...container.querySelectorAll("g")].map((g) => g.querySelector("path")!.getAttribute("d")!);
  expect(paths).toHaveLength(2);
  expect(paths[0]).toMatch(/^M1 2 .* 500 600$/);
  expect(paths[1]).toMatch(/^M500 600 .* 9 9$/);
});

it("both offices give everybody a seat, a screen's light and a card inside the picture", () => {
  for (const system of ["windows", "mac"] as const) {
    for (const key of Object.keys(PEOPLE[system])) {
      const [x, y, w, h] = OFFICES[system].cabin[key];
      const [hx, hy, hw, hh] = PEOPLE[system][key].head;
      expect(hx + hw / 2, `${system} ${key}`).toBeGreaterThan(x);
      expect(hx + hw / 2).toBeLessThan(x + w);
      expect(hy + hh / 2).toBeGreaterThan(y);
      expect(hy + hh / 2).toBeLessThan(y + h);
      expect(LIFE[system].screens[key]).toBeTruthy();
    }
  }
});

it("leans towards the mouse and never further than its limit", () => {
  expect(tiltTarget({ x: 1, y: 0 }, 0)).toEqual({ rx: MAX_TILT, ry: MAX_TURN });
  for (let t = 0; t < 100_000; t += 777) expect(Math.abs(tiltTarget(null, t).ry)).toBeLessThanOrEqual(MAX_TURN);
});

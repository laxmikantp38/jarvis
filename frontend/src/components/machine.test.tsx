import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MachineMeter, loadColour } from "./MachineMeter";

vi.mock("../lib/live", () => ({ useLive: () => ({ overview: { machine: { cpu: 12, memory: 80, disk: 95, uptime_hours: 1 } } }) }));
vi.mock("../lib/resource", () => ({ useResource: () => ({ data: null, error: "", loading: true }) }));

afterEach(cleanup);

it("shows CPU, RAM and disk with a colour for how loaded each is", () => {
  render(<MachineMeter />);
  const meter = screen.getByTestId("machine-meter");
  expect(meter.textContent).toContain("CPU12%");
  expect(meter.textContent).toContain("RAM80%");
  expect(meter.textContent).toContain("Disk95%");
  expect(loadColour(10)).toBe("#19d3ff");
  expect(loadColour(80)).toBe("#FFB547");
  expect(loadColour(95)).toBe("#FF4D5E");
});

import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { Figure } from "./Figure";
import { openness } from "./Mouth";

afterEach(cleanup);
const mouth = (box: HTMLElement) => box.querySelector('[data-life="mouth"]');

it("is closed in a pause and opens with the voice", () => {
  for (const t of [0, 0.1, 1.7]) expect(openness(0.05, t)).toBe(0);
  const most = (level: number) => Math.max(...Array.from({ length: 60 }, (_, i) => openness(level, i / 30)));
  expect(most(0.6)).toBeGreaterThan(0.9);
  expect(most(0.6)).toBeLessThanOrEqual(1);
  expect(most(0.25)).toBeLessThan(most(0.6));
});

it("only whoever is talking has a moving mouth, in both offices", () => {
  for (const system of ["windows", "mac"] as const) {
    expect(mouth(render(<Figure system={system} memberKey="assistant" talking />).container)).toBeTruthy();
    expect(mouth(render(<Figure system={system} memberKey="assistant" />).container)).toBeNull();
    expect(mouth(render(<Figure system={system} memberKey="assistant" talking still />).container)).toBeNull();
  }
});

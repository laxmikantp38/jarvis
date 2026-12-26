import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { ReadingCell } from "./Insights";
import { TestBadge } from "./parts";

afterEach(cleanup);

it("says a missing metric is not available, with the reason, and shows a real 0 as 0", () => {
  render(<ReadingCell reading={{ stage: "48h", fetched_at: "2026-12-09T10:00:00Z", metrics: { likes: 0, reach: null }, reason: "token lacks instagram_manage_insights" }} />);
  expect(screen.getByText("0")).toBeTruthy();
  expect(screen.getByText("not available")).toBeTruthy();
  expect(screen.getByText(/Not available: token lacks instagram_manage_insights/)).toBeTruthy();
});

it("marks test records TEST", () => {
  render(<TestBadge test />);
  expect(screen.getByText("TEST")).toBeTruthy();
});

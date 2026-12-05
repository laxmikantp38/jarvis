import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FLASH_MS } from "../lib/office";
import type { LiveEvent } from "../lib/types";
import { useFlashes } from "./office/data";

let current: LiveEvent | null = null;
vi.mock("../lib/live", () => ({ useLive: () => ({ lastEvent: current }) }));

const event = (id: number, type: string): LiveEvent => ({ id, at: "", type, member: "qa", job_id: "j", project: "", data: {} });

afterEach(() => { vi.useRealTimers(); current = null; });

it("clears a finished flash after 6 s even though agent.completed follows at once", () => {
  vi.useFakeTimers();
  current = event(1, "task.completed");
  const { result, rerender } = renderHook(() => useFlashes());
  expect(result.current.qa).toBe("completed");
  current = event(2, "agent.completed");
  rerender();
  expect(result.current.qa).toBe("completed");
  act(() => { vi.advanceTimersByTime(FLASH_MS); });
  expect(result.current.qa).toBeUndefined();
});

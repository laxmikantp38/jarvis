import { expect, it } from "vitest";
import { SECTIONS, sectionFor } from "./sections";

it("has the 13 sections and names none of the old pages", () => {
  expect(SECTIONS).toHaveLength(13);
  expect(JSON.stringify(SECTIONS)).not.toMatch(/href|\/marketing|\/projects\//);
});

it("matches the section from the route, including deeper paths", () => {
  expect(sectionFor("/")?.label).toBe("Command Center");
  expect(sectionFor("/tasks")?.label).toBe("Task Manager");
  expect(sectionFor("/tasks/42")?.label).toBe("Task Manager");
  expect(sectionFor("/nothing")).toBeUndefined();
});

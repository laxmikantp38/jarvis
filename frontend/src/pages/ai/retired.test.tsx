import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { AiModel, AiRegistry } from "../../lib/types";
import { RetiredModels } from "./RetiredModels";

const old = { ref: "nvidia:old", label: "Old model", retired: true, replacement: { ref: "nvidia:new", label: "New model" } };
const reg = (models: Partial<AiModel>[]) =>
  ({ models, employees: [{ models: ["nvidia:old"] }], shared_lists: [] }) as unknown as AiRegistry;

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("replaces a retired model only after the owner confirms", async () => {
  const fetch = vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ ok: true, message: "Replaced." }) }));
  vi.stubGlobal("fetch", fetch);
  const confirm = vi.fn(() => false);
  vi.stubGlobal("confirm", confirm);
  const done = vi.fn();
  render(<RetiredModels reg={reg([old])} done={done} />);
  expect(screen.getByText("Retired by the provider")).toBeTruthy();
  fireEvent.click(screen.getByText("Replace with New model"));
  expect(fetch).not.toHaveBeenCalled();
  confirm.mockReturnValue(true);
  fireEvent.click(screen.getByText("Replace with New model"));
  await waitFor(() => expect(done).toHaveBeenCalledWith("Replaced."));
});

it("shows nothing when no listed model is retired", () => {
  const view = render(<RetiredModels reg={reg([{ ...old, retired: false }])} done={vi.fn()} />);
  expect(view.container.textContent).toBe("");
});

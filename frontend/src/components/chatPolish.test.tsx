import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, test, vi } from "vitest";
import { ChatLines } from "./Conversation";
import { ChatOrb, Typing } from "./ChatChrome";
import { agoShort, Fresh } from "./Skeleton";
import { Tile } from "../pages/command/parts";
import { CommandSkeleton } from "../pages/command/skeleton";

vi.mock("../lib/live", () => ({ useLive: () => ({ lastEvent: null }) }));

const long = "The site is up. Orders rose 12%. Three carts were abandoned.\n- more detail\n- even more";

test("a job's result shows its short brief, and the full text only behind Details", () => {
  render(<ChatLines lines={[{ id: 1, at: "09:00", speaker: "chief", text: long, brief: "The site is up. Orders rose 12%.", job: "j42" }]} onSend={() => undefined} />);
  expect(screen.getByText("The site is up. Orders rose 12%.")).toBeTruthy();
  expect(screen.queryByText("even more")).toBeNull();
  expect(screen.queryByText(/j42/)).toBeNull();
  fireEvent.click(screen.getByText("Details"));
  expect(screen.getByText("even more")).toBeTruthy();
  expect(screen.getByText("Job j42")).toBeTruthy();
});

test("lines without a brief are shown whole, with the day divider and a hover time", () => {
  render(<ChatLines lines={[{ id: 1, at: "09:05", day: "29 Nov", speaker: "you", text: "hello there", job: "" }]} onSend={() => undefined} />);
  expect(screen.getByText("hello there")).toBeTruthy();
  expect(screen.getByRole("separator").textContent).toContain("29 Nov");
  expect(screen.getByText("09:05")).toBeTruthy();
  expect(screen.queryByText("Details")).toBeNull();
});

test("the minimised orb shows how many replies are waiting", () => {
  const { rerender } = render(<ChatOrb count={0} onOpen={() => undefined} />);
  expect(screen.queryByRole("status")).toBeNull();
  rerender(<ChatOrb count={3} onOpen={() => undefined} />);
  expect(screen.getByRole("status").textContent).toBe("3");
  expect(screen.getByLabelText("Open conversation (new reply)")).toBeTruthy();
});

test("typing line has the name and three dots", () => {
  const { container } = render(<Typing name="Ravi Sharma" />);
  expect(screen.getByText("Ravi Sharma is typing")).toBeTruthy();
  expect(container.querySelectorAll(".typing-dots span")).toHaveLength(3);
});

test("the Command Center skeleton is a busy placeholder, not a spinner", () => {
  render(<CommandSkeleton />);
  expect(screen.getByRole("status").getAttribute("aria-busy")).toBe("true");
  expect(screen.getAllByTestId("skeleton").length).toBeGreaterThanOrEqual(10);
});

test("a tile can show a skeleton while its number loads", () => {
  render(
    <MemoryRouter>
      <Tile icon="M0 0" tone="#00BFFF" value="5" label="Completed" loading />
    </MemoryRouter>,
  );
  expect(screen.getByTestId("skeleton")).toBeTruthy();
  expect(screen.queryByText("5")).toBeNull();
});

test("a linked tile goes to its page", () => {
  render(
    <MemoryRouter initialEntries={["/"]}>
      <Routes>
        <Route path="/" element={<Tile icon="M0 0" tone="#00BFFF" value="4" label="Workspaces" to="/workspaces" />} />
        <Route path="/workspaces" element={<p>workspaces page</p>} />
      </Routes>
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByRole("link", { name: /Workspaces/ }));
  expect(screen.getByText("workspaces page")).toBeTruthy();
});

test("freshness reads in seconds, then minutes", () => {
  expect(agoShort(1000, 2000)).toBe("just now");
  expect(agoShort(0, 12_000)).toBe("12s ago");
  expect(agoShort(0, 180_000)).toBe("3m ago");
  render(<Fresh at={Date.now() - 20_000} />);
  expect(screen.getByText(/Updated 2\ds ago|Updated 20s ago/)).toBeTruthy();
});

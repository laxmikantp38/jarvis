import type { Space } from "../../lib/spaces";
import type { Overview } from "../../lib/types";

export interface Mission {
  key: string;
  label: string;
  note: string;
  tone: "done" | "open" | "working" | "attention";
}

const host = (s: Space) => s.site.replace(/^https?:\/\//, "").replace(/\/.*$/, "") || s.name;

/** What each part of the business is doing now, only from what the service reports. */
export function missionsOf(spaces: Space[], data: Overview): Mission[] {
  const shops = spaces.filter((s) => s.division !== "personal").slice(0, 3).map((s): Mission => {
    const own = { key: s.key, label: host(s) };
    if (s.in_progress) return { ...own, note: `${s.in_progress} in progress`, tone: "working" };
    return s.open ? { ...own, note: `${s.open} open`, tone: "open" } : { ...own, note: "All done", tone: "done" };
  });
  const waiting = data.kpis.approvals;
  return waiting ? [...shops, { key: "", label: "Waiting for you", note: `${waiting} to approve`, tone: "attention" }] : shops;
}

/** "Rs 1,280.00" as a number; nothing when it is not one. */
export const rupees = (shown?: string) => {
  const n = Number((shown ?? "").replace(/[^0-9.]/g, "").replace(/^\./, ""));
  return shown && Number.isFinite(n) ? n : null;
};
export const inRupees = (n: number | null) => (n === null ? "–" : `₹${Math.round(n).toLocaleString("en-IN")}`);

import { NavLink } from "react-router-dom";
import { CountBadge } from "../components/ui";
import { useLive } from "../lib/live";
import { colourOf, selectorOptions } from "../lib/workspaces";
import { MODULE_NAV, SECTIONS, WORKSPACE_OVERVIEW } from "./sections";

/** Every page, in order, with the short word under its icon. */
const PAGES: [path: string, word: string][] = [
  ["", "Home"], ["office", "Office"], ["workspaces", "Spaces"], ["projects", "Projects"], ["team", "Team"], ["tasks", "Tasks"],
  ["social", "Social"], ["chiku", "Chiku"], ["creator", "Creator"], ["content", "Studio"], ["calendar", "Calendar"], ["dev", "Dev"],
  ["desktop", "Desktop"], ["reports", "Reports"], ["activity", "Activity"], ["ai", "AI"], ["alarms", "Alarms"],
  ["automations", "Auto"], ["notifications", "Alerts"], ["settings", "Settings"],
];
const TILE: Record<string, string> = { ghumr: "#E8445A", bazaar: "#F58A1F", railzy: "#19B5C8", etu: "#8A5CF6" };
const ALL_PAGES = [...SECTIONS, ...MODULE_NAV, WORKSPACE_OVERVIEW];

/** All pages as icons, in the header of every page. `words` is off where the window is too narrow for them; `office` where the office is a page of its own. */
export function PageIcons({ waiting, words, office }: { waiting: number; words: boolean; office: boolean }) {
  const { overview, workspaces } = useLive();
  const spaces = selectorOptions(workspaces, overview?.projects);
  return (
    <nav aria-label="Sections" className="page-icons flex min-w-0 items-center overflow-x-auto">
      {PAGES.filter(([path]) => office || path !== "office").map(([path, word]) => {
        const page = ALL_PAGES.find((s) => s.path === path)!;
        return (
          <span key={path} className="contents">
            <NavLink to={`/${path}`} end={path === ""} aria-label={page.label} title={page.label} className="page-icon relative flex shrink-0 flex-col items-center justify-center rounded-xl" style={{ width: words ? 61 : 46, height: words ? 60 : 48 }}>
              <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={page.icon} /></svg>
              {words && <span className="mt-[5px] text-[12.5px] font-medium leading-none">{word}</span>}
              {path === "notifications" && waiting > 0 && <span className="absolute right-0 top-0"><CountBadge n={waiting} /></span>}
            </NavLink>
            {path === "workspaces" && spaces.map((w) => (
              <NavLink key={w.key} to={`/w/${w.key}`} aria-label={w.name} title={w.name} className="page-icon grid h-[44px] w-[34px] shrink-0 place-items-center rounded-xl">
                <span aria-hidden className="grid h-[25px] w-[25px] place-items-center rounded-md text-[13px] font-bold text-white" style={{ background: TILE[w.key] ?? colourOf(w.key) }}>{w.name.replace(/^GHUMR\s+/, "").slice(0, 1).toUpperCase()}</span>
              </NavLink>
            ))}
          </span>
        );
      })}
    </nav>
  );
}

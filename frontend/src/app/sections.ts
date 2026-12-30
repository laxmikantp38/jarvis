import { matchPath } from "react-router-dom";

export interface Section {
  path: string;
  label: string;
  icon: string;
}

/** The 13 sections, in the boards' order. */
export const SECTIONS: Section[] = [
  { path: "", label: "Command Center", icon: "M3 12l9-9 9 9M5 10v10h5v-6h4v6h5V10" },
  {
    path: "office",
    label: "Virtual Office",
    icon: "M4 21V8l8-5 8 5v13M9 21v-6h6v6",
  },
  {
    path: "projects",
    label: "Projects",
    icon: "M3 7h6l2 2h10v10H3z",
  },
  {
    path: "team",
    label: "Team Management",
    icon: "M16 11a4 4 0 10-8 0 4 4 0 008 0zM4 21c0-4 4-6 8-6s8 2 8 6",
  },
  {
    path: "tasks",
    label: "Task Manager",
    icon: "M5 12l4 4 10-10M4 5h16v14H4z",
  },
  {
    path: "content",
    label: "Content Studio",
    icon: "M4 5h16v14H4zM10 9l5 3-5 3z",
  },
  {
    path: "calendar",
    label: "Marketing Calendar",
    icon: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4",
  },
  {
    path: "dev",
    label: "Development Center",
    icon: "M8 8l-5 4 5 4M16 8l5 4-5 4M14 5l-4 14",
  },
  {
    path: "reports",
    label: "Reports & Analytics",
    icon: "M5 20V10M12 20V4M19 20v-7",
  },
  {
    path: "ai",
    label: "AI Control Center",
    icon: "M12 3v4M12 17v4M3 12h4M17 12h4M7 7l10 10M17 7L7 17",
  },
  {
    path: "alarms",
    label: "Alarms & Scheduler",
    icon: "M12 7v5l3 2M5 3L2 6M19 3l3 3M12 21a8 8 0 100-16 8 8 0 000 16z",
  },
  {
    path: "notifications",
    label: "Notifications",
    icon: "M6 17V11a6 6 0 1112 0v6l2 2H4zM10 21h4",
  },
  {
    path: "settings",
    label: "Settings",
    icon: "M12 15.200a3.200 3.200 0 100-6.400 3.200 3.200 0 000 6.400zM19.400 13.500l1.600 1.200-1.900 3.300-1.900-.7a7.600 7.600 0 01-2 1.200l-.3 2h-3.800l-.3-2a7.600 7.600 0 01-2-1.200l-1.900.7L5 14.700l1.600-1.200a7.700 7.700 0 010-3L5 9.300 6.900 6l1.900.7a7.600 7.600 0 012-1.200l.3-2h3.800l.3 2a7.600 7.600 0 012 1.200l1.900-.7L21 9.300l-1.600 1.200a7.700 7.700 0 010 3z",
  },
];

export const SPACE_ICON = "M3 7h18M3 12h18M3 17h18";

/** The fixed workspace entries; the workspaces themselves come from /api/projects. */
export const WORKSPACE_OVERVIEW: Section = {
  path: "workspaces", label: "Workspace Overview", icon: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
};
export const MODULE_NAV: Section[] = [
  { path: "desktop", label: "Desktop Control", icon: "M3 5h18v11H3zM9 20h6M12 16v4" },
  { path: "social", label: "Business Social Media", icon: "M4 5h16v10H9l-5 4zM8 9h8M8 12h5" },
  { path: "chiku", label: "Chiku Jobs", icon: "M9 18V6l10-2v12M9 18a3 3 0 11-6 0 3 3 0 016 0zM19 16a3 3 0 11-6 0 3 3 0 016 0z" },
  { path: "creator", label: "Personal Creator Studio", icon: "M4 7h11v10H4zM15 10l5-3v10l-5-3z" },
  { path: "activity", label: "Activity Log", icon: "M3 12h4l3-8 4 16 3-8h4" },
  { path: "automations", label: "Automations", icon: "M4 4h16v16H4zM8 9l3 3-3 3M13 15h3" },
];
/** Any workspace page, for the breadcrumb; the Shell swaps in the workspace's own name. */
export const WORKSPACE_PAGE: Section = { path: "w/:key", label: "Workspace", icon: SPACE_ICON };

/** Pages reachable from the top bar and the Command Center but not listed in the header. */
const EXTRA: Section[] = [{ path: "approvals", label: "Approvals", icon: "" }];

/** The section a pathname belongs to: the same patterns the router's routes use. */
export function sectionFor(pathname: string): Section | undefined {
  return [...SECTIONS, WORKSPACE_OVERVIEW, WORKSPACE_PAGE, ...MODULE_NAV, ...EXTRA].find((s) =>
    s.path === "" ? pathname === "/" || pathname === "" : matchPath({ path: `/${s.path}/*` }, pathname) !== null,
  );
}

/** The line under the page title in the top bar. Pages not listed here show none. */
const SUBTITLES: Record<string, string> = {
  office: "Your AI Team at Work",
  projects: "Every workspace and what is moving",
  team: "Roles, workload and settings for each employee",
  tasks: "Board, list and timeline of every job",
  content: "Create marketing content, UGC videos and social assets",
  calendar: "Plan, create and schedule content across platforms",
  dev: "Code, build and test your projects",
  reports: "Business performance, team productivity and AI usage",
  ai: "Models, health, fallbacks and cost",
  alarms: "Alarms that keep going until you answer",
  automations: "Scheduled jobs for your team, with every run",
  notifications: "Everything that reached you",
  settings: "Configuration, connections and preferences",
  approvals: "Waiting on you",
  chiku: "Muse reels, their music and approval status",
  activity: "Every command, from the task to the outcome",
  desktop: "What the assistant may do on this computer",
};

export function subtitleFor(pathname: string, owner: string): string {
  const section = sectionFor(pathname);
  if (!section) return "";
  if (section.path === "") return owner ? `Welcome back, ${owner}` : "Welcome back";
  return SUBTITLES[section.path] ?? "";
}

import { matchPath } from "react-router-dom";

export interface Section {
  path: string;
  label: string;
  icon: string;
  /** What this section will be, shown until it is built. */
  coming: string;
}

/** The 13 sections, in the boards' order. */
export const SECTIONS: Section[] = [
  { path: "", label: "Command Center", icon: "M3 12l9-9 9 9M5 10v10h5v-6h4v6h5V10", coming: "" },
  {
    path: "office",
    label: "Virtual Office",
    icon: "M4 21V8l8-5 8 5v13M9 21v-6h6v6",
    coming: "The shared office floor with every employee at their desk.",
  },
  {
    path: "projects",
    label: "Projects",
    icon: "M3 7h6l2 2h10v10H3z",
    coming: "One workspace per project with its tasks, memory and assets.",
  },
  {
    path: "team",
    label: "Team Management",
    icon: "M16 11a4 4 0 10-8 0 4 4 0 008 0zM4 21c0-4 4-6 8-6s8 2 8 6",
    coming: "Roles, workload and settings for each employee.",
  },
  {
    path: "tasks",
    label: "Task Manager",
    icon: "M5 12l4 4 10-10M4 5h16v14H4z",
    coming: "Board, list and timeline views of every job.",
  },
  {
    path: "content",
    label: "Content Studio",
    icon: "M4 5h16v14H4zM10 9l5 3-5 3z",
    coming: "Scripts, storyboards and renders, with approval before anything goes out.",
  },
  {
    path: "calendar",
    label: "Marketing Calendar",
    icon: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4",
    coming: "A weekly and monthly plan from idea to published.",
  },
  {
    path: "dev",
    label: "Development Center",
    icon: "M8 8l-5 4 5 4M16 8l5 4-5 4M14 5l-4 14",
    coming: "Branches, builds, tests and deploys.",
  },
  {
    path: "reports",
    label: "Reports & Analytics",
    icon: "M5 20V10M12 20V4M19 20v-7",
    coming: "Tasks, quality, videos, model cost and uptime, from real data.",
  },
  {
    path: "ai",
    label: "AI Control Center",
    icon: "M12 3v4M12 17v4M3 12h4M17 12h4M7 7l10 10M17 7L7 17",
    coming: "Models per employee, health, fallbacks and cost.",
  },
  {
    path: "alarms",
    label: "Alarms & Scheduler",
    icon: "M12 7v5l3 2M5 3L2 6M19 3l3 3M12 21a8 8 0 100-16 8 8 0 000 16z",
    coming: "One-time and repeating alarms that keep going until you answer.",
  },
  {
    path: "notifications",
    label: "Notifications",
    icon: "M6 17V11a6 6 0 1112 0v6l2 2H4zM10 21h4",
    coming: "Everything that reached you, and what was held back.",
  },
  {
    path: "settings",
    label: "Settings",
    icon: "M12 15a3 3 0 100-6 3 3 0 000 6zM19 12l2-1-1-3-2 .5-1.5-1.5.5-2-3-1-1 2h-2l-1-2-3 1 .5 2L6 8.5 4 8l-1 3 2 1v2l-2 1 1 3 2-.5 1.5 1.5-.5 2 3 1 1-2h2l1 2 3-1-.5-2 1.5-1.5 2 .5 1-3-2-1z",
    coming: "Configuration, connections and preferences.",
  },
];

export const SPACE_ICON = "M3 7h18M3 12h18M3 17h18";

/** The fixed workspace entries; the workspaces themselves come from /api/projects. */
export const WORKSPACE_OVERVIEW: Section = {
  path: "workspaces", label: "Workspace Overview", icon: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z", coming: "",
};
export const MODULE_NAV: Section[] = [
  { path: "social", label: "Business Social Media", icon: "M4 5h16v10H9l-5 4zM8 9h8M8 12h5", coming: "" },
  { path: "creator", label: "Personal Creator Studio", icon: "M4 7h11v10H4zM15 10l5-3v10l-5-3z", coming: "" },
  { path: "activity", label: "Activity Log", icon: "M3 12h4l3-8 4 16 3-8h4", coming: "" },
  { path: "automations", label: "Automations", icon: "M4 4h16v16H4zM8 9l3 3-3 3M13 15h3", coming: "" },
];
/** Any workspace page, for the breadcrumb; the Shell swaps in the workspace's own name. */
export const WORKSPACE_PAGE: Section = { path: "w/:key", label: "Workspace", icon: SPACE_ICON, coming: "" };

/** Pages reachable from the top bar and the Command Center but not listed in the sidebar. */
const EXTRA: Section[] = [{ path: "approvals", label: "Approvals", icon: "", coming: "" }];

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
  activity: "Every command, from the task to the outcome",
};

export function subtitleFor(pathname: string, owner: string): string {
  const section = sectionFor(pathname);
  if (!section) return "";
  if (section.path === "") return owner ? `Welcome back, ${owner}` : "Welcome back";
  return SUBTITLES[section.path] ?? "";
}

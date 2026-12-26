import type { LiveEvent } from "./types";

export type Division = "business" | "personal" | "";

export interface SiteHealth {
  url: string;
  /** null when the workspace has no site to check. */
  ok: boolean | null;
  status: number;
  ms: number;
  error: string;
  checked_at: string;
}

export interface SocialAccount {
  platform: string;
  handle: string;
  url: string;
  connected: boolean;
  credential: string;
  /** YouTube only: the connected channel (never a token). */
  channel_title?: string;
  channel_id?: string;
}

export interface WorkCounts {
  open: number;
  in_progress: number;
  completed: number;
}

export interface ProjectDoc {
  key: string;
  name: string;
  objective: string;
  status: string;
  site: string;
  repo: string;
  brand: string;
  summary: string;
  division: Division;
  workspace: boolean;
}

export interface WorkspaceSummary extends ProjectDoc {
  social_accounts: SocialAccount[];
  open_jobs: number;
  memory_entries: number;
  health?: SiteHealth;
  counts?: WorkCounts;
}

export interface JobRow {
  id: string;
  member: string;
  title: string;
  status: string;
  open: boolean;
  priority: string;
  created_at: string;
  finished_at: string | null;
  result: string;
  deadline: string | null;
  tokens: number;
}

export interface AssetRow {
  id: string;
  brand: string;
  kind: string;
  title: string;
  status: string;
  created_at: string;
  published: Record<string, string>;
  path: string;
  caption: string;
  plan_id: string;
  errors: Record<string, string>;
}

export interface MemoryRow {
  id: number;
  kind: string;
  text: string;
  source: string;
  pinned: boolean;
  created_at: string;
}

export interface WorkspaceDoc {
  project: ProjectDoc;
  social_accounts: SocialAccount[];
  jobs: { open: JobRow[]; recent: JobRow[] };
  events: LiveEvent[];
  assets: AssetRow[];
  memory: MemoryRow[];
  memory_total: number;
  memory_offset: number;
  health: SiteHealth;
  counts: WorkCounts;
}

export interface PlatformAnalytics {
  platform: string;
  handle: string;
  connected: boolean;
  published: number;
  /** Stored numbers; `unavailable` names each metric the platform would not give, with the reason. */
  stats: { posts_counted: number; metrics: Record<string, number>; unavailable?: Record<string, string> } | null;
  note: string;
}

export interface WorkspaceAnalytics {
  key: string;
  jobs: { total: number; open: number; completed: number; failed: number; cancelled: number; tokens: number };
  publishing: { assets: number; by_status: Record<string, number>; live: Record<string, number> };
  platforms: PlatformAnalytics[];
  content: {
    items: number; published: number; readings: number; views: number; likes: number; comments: number; followers_gained: number;
  } | null;
}

export interface PostRow extends AssetRow {
  stage: string;
  can_publish: boolean;
  /** Why publishing is not offered (a partly published post), else empty. */
  blocked: string;
  product_url: string;
  made_by: string;
}

export interface PlannedPost {
  stage: "planned";
  day: string;
  format: string;
  platforms: string[];
  angle: string;
  plan_id: string;
  status: string;
}

export interface Campaign {
  id: string;
  title: string;
  strategy: string;
  created_at: string;
  posts: number;
  first: string | null;
  last: string | null;
}

export interface SocialWorkspace {
  key: string;
  name: string;
  site: string;
  division: "business";
  accounts: SocialAccount[];
  campaigns: Campaign[];
  planned: PlannedPost[];
  posts: PostRow[];
  videos: PostRow[];
  captions: { asset_id: string; title: string; caption: string; status: string }[];
  counts: { planned: number; created: number; waiting_approval: number; published: number };
}

export interface CreatorCopy {
  platform: string;
  title: string;
  hook: string;
  description: string;
  tags: string[];
  caption: string;
}

export interface CreatorItem {
  id: string;
  idea: string;
  format: string;
  stage: string;
  concept: string;
  publish_on: string | null;
  platforms: string[];
  missing_copy: string[];
  thumbnail_idea: string;
  footage_ref: string;
  learnings: string;
  copy: CreatorCopy[];
}

export interface Creator {
  workspace: { key: string; name: string; site: string };
  accounts: SocialAccount[];
  calendar: {
    days: { on: string; items: { id: string; idea: string; stage: string }[] }[];
    gaps: { on: string; reason: string; suggestion: string }[];
    ready: number;
    thin: boolean;
  };
  footage: { clips: number; days_to_fill: number; shortfall: number; short: boolean; summary: string };
  pipeline: CreatorItem[];
  ideas: CreatorItem[];
  tasks: JobRow[];
  seo: (CreatorCopy & { item_id: string; idea: string })[];
  thumbnails: { item_id: string; idea: string; thumbnail_idea: string }[];
  shorts: CreatorItem[];
  performance: {
    note: string;
    readings: {
      item_id: string; platform: string; measured_on: string; views: number; likes: number;
      comments: number; shares: number; followers_gained: number;
    }[];
    findings: string[];
    totals: WorkspaceAnalytics["content"];
  };
  channels: PlatformAnalytics[];
}

export type CalendarKind = "post" | "reel" | "deadline" | "trigger";

export interface CalendarItem {
  id: string;
  kind: CalendarKind;
  title: string;
  detail: string;
  day: string;
  at: string | null;
  /** "" for an item that belongs to no workspace (a trigger, an unassigned deadline). */
  workspace: string;
  workspace_name: string;
  status: string;
  /** A social post: its publication id, whether it is a TEST record, and whether it can still move. */
  publication?: string;
  test?: boolean;
  can_reschedule?: boolean;
}

export interface CalendarDoc {
  from: string;
  to: string;
  workspace: string;
  workspaces: { key: string; name: string; division: Division }[];
  /** Which sources were cut short by a scan limit, so the page can say the view may be incomplete. */
  truncated: string[];
  items: CalendarItem[];
}

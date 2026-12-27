/** The social dashboard's documents: overview, approval centre, calendar and post numbers. */

export interface AccountHealth {
  ok: boolean;
  summary: string;
  missing?: string[];
  expires_at?: string | null;
  checked_at?: string;
}

export interface OverviewAccount {
  platform: string;
  handle: string;
  url: string;
  connected: boolean;
  health: AccountHealth | null;
}

export interface OverviewSpace {
  key: string;
  name: string;
  brand: string;
  mode: "test" | "live";
  test: boolean;
  accounts: OverviewAccount[];
  counts: { upcoming: number; pending_approval: number; published: number; failed: number };
}

export interface SocialOverview {
  workspaces: OverviewSpace[];
}

export interface MediaRef {
  id: string;
  brand?: string;
  kind: string;
  title: string;
  product_title?: string;
  product_url: string;
  status?: string;
  url: string;
  /** A carousel's further images. */
  slides?: string[];
  made_by?: string;
}

export interface ContentPackage {
  campaign: string;
  ig_caption: string;
  fb_caption: string;
  hashtags: string[];
  cta: string;
  link: string;
  platforms: string[];
  proposed_time: string | null;
  format: string;
  /** Other words the same approval makes public: a YouTube title, first comments, a story. */
  also_public?: { label: string; text: string }[];
}

export interface QaResult {
  passed: boolean;
  reasons: string[];
  version?: string;
  checked_at?: string;
}

export interface Publication {
  id: string;
  asset_id: string;
  platform: string;
  mode: string;
  test: boolean;
  status: "pending" | "in_flight" | "published" | "failed";
  version: string;
  attempts: number;
  url: string;
  error: string;
  approval_id: string;
  scheduled_for: string | null;
  published_at: string | null;
  created_at: string | null;
}

export interface PendingPost {
  id: string;
  action: string;
  requested_at: string;
  expires_at: string;
  left_minutes: number;
  asset: MediaRef;
  package: ContentPackage | Record<string, never>;
  asked_platforms: string[];
  scheduled: string;
  version: string;
  qa: QaResult | null;
  mode: string;
  test: boolean;
  job: { id: string; title: string; member: string } | null;
}

export interface DecidedPost {
  id: string;
  outcome: "granted" | "used" | "refused" | "expired" | string;
  requested_at: string;
  decided_at: string;
  decided_by: string;
  asset: MediaRef;
  version: string;
  publications: Publication[];
}

export interface ApprovalCentre {
  pending: PendingPost[];
  history: DecidedPost[];
}

export interface CalendarPost extends Publication {
  asset: MediaRef;
  can_reschedule: boolean;
}

export interface SocialCalendar {
  from: string;
  to: string;
  days: Record<string, CalendarPost[]>;
}

export interface Reading {
  stage: "48h" | "7d" | "manual" | string;
  fetched_at: string;
  /** null = the platform would not give it (see `reason`); never the same as 0. */
  metrics: Record<string, number | null>;
  reason: string;
}

export interface MeasuredPost extends Publication {
  asset: MediaRef;
  stages: Record<string, Reading>;
  note: string;
}

export interface SocialInsights {
  posts: MeasuredPost[];
}

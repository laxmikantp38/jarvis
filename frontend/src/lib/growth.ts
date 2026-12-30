/** The shapes /api/growth returns (see aos/entrypoints/api/growth_api.py). */

export interface GrowthEvidence { metric: string; label: string; value: string; basis: string }

export interface GrowthRec {
  id: string; kind: string; title: string; action: string; evidence: GrowthEvidence[];
  expected_effect: string; risk: string; cost: string; status: string; delegate_to: string;
  data_gaps: string[]; job_id: string;
}

export interface GrowthProductRow { title: string; units: number; sales_ex_tax: string }

export interface GrowthSearchRow { key: string; clicks: number; impressions: number; ctr: string; position: string }

export interface GrowthWeb {
  connected: boolean; ga4_ok: boolean; search_ok: boolean; ga4_period: string; search_period: string;
  sessions: number | null; users: number | null;
  channels: { source_medium: string; sessions: number; users: number; share: string }[];
  landing: { page: string; sessions: number }[];
  funnel: { event: string; label: string; count: number; drop: string | null }[];
  conversion: { pct: string | null; basis: string; orders: number | null; thin: boolean };
  queries: GrowthSearchRow[]; pages: GrowthSearchRow[];
  low_ctr_pages: GrowthSearchRow[]; opportunities: GrowthSearchRow[];
  cautions: string[]; data_quality: string;
}

export interface GrowthMerchant {
  ok: boolean; note?: string; products?: number | null; shop_published?: number | null;
  vs_published?: number | null; complete?: boolean;
  destinations?: { key: string; label: string; approved: number; pending: number; disapproved: number; not_listed: number }[];
  issues?: { code: string; description: string; severity: string; count: number; examples: string[] }[];
  performance?: { period: string; impressions: number; clicks: number; ctr: string | null } | null;
  performance_note?: string; cautions?: string[];
}

export interface GrowthReport {
  kind: string; generated_at: string; period: { from: string; to: string };
  available: boolean; reason: string; metrics: Record<string, string>;
  products: { top: GrowthProductRow[]; bottom: GrowthProductRow[] } | null;
  margin: { contribution: string; contribution_pct: string; contribution_basis: string } | null;
  web?: GrowthWeb | null;
  merchant?: GrowthMerchant | null;
  cautions: string[]; gaps: string[]; text: string;
}

/** Today's reels and where the day's plan stands (see aos/app/marketing/daily_run.py). */
export interface GrowthReels {
  lead: string; target: number; made: number; sent: number; published: number;
  plan: "not_needed" | "not_proposed" | "waiting" | "approved" | "refused" | "lapsed";
}

export interface GrowthDoc {
  reels?: GrowthReels | null;
  /** The last daily reports' revenue, oldest first. */
  days?: { day: string; revenue: string }[];
  ok: boolean; daily: GrowthReport | null; weekly: GrowthReport | null; recommendations: GrowthRec[];
  budget: { ceiling: string; spent: string; remaining: string; paid_ads: string };
  entries: { id: string; at: string; amount: string; purpose: string }[];
}

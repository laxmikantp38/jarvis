/** Chiku / Muse jobs, the music chosen for them and the bridge status. Every parser is defensive: a missing field never throws. */

export interface ChikuStatus {
  assistant: boolean;
  bridge: { running: boolean; detail: string; url: string };
  tailscale: { running: boolean; detail: string; url: string };
  telegram: boolean;
  publishMode: "test" | "live" | "unknown";
}

export interface ChikuJob {
  id: string;
  productName: string;
  price: number | null;
  sizes: string;
  productUrl: string;
  status: string;
  platforms: string[];
  createdAt: string;
  approvalId: string;
  approvalState: string;
  urls: Record<string, string>;
  error: string;
  musicChosen: string;
  musicReason: string;
  mode: string;
  pinComment: string;
  brief: ChikuBrief | null;
}

/** Kabir's brief for a reel: which brief, which revision, where it stands, what he asked to change. */
export interface ChikuBrief { briefId: string; jobId: string; revision: number; status: string; feedback: string; product: string }

export interface ChikuComment { platform: string; id: string; text: string; status: string; pin: string }
export interface ChikuStory { platform: string; status: string; reason: string }

export interface ChikuJobDetail extends ChikuJob {
  captionInstagram: string;
  captionFacebook: string;
  firstComment: string;
  /** Every word the approval covers, in full, as it is posted. */
  goesPublic: { label: string; text: string }[];
  finalVideo: string;
  comments: ChikuComment[];
  stories: ChikuStory[];
  result: unknown;
  job: unknown;
}

export interface MusicGroup { name: string; count: number; tracks: string[] }
export interface MusicJob { jobId: string; type: string; mood: string; keywords: string[]; chosen: string; why: string }
export interface ChikuMusic { folder: string; total: number; groups: MusicGroup[]; jobs: MusicJob[] }

type Obj = Record<string, unknown>;
const obj = (v: unknown): Obj => (v && typeof v === "object" && !Array.isArray(v) ? (v as Obj) : {});
const str = (v: unknown): string => (typeof v === "string" ? v : typeof v === "number" ? String(v) : "");
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const strs = (v: unknown): string[] => (Array.isArray(v) ? v.map(str).filter(Boolean) : typeof v === "string" && v ? [v] : []);
const bool = (v: unknown): boolean => v === true;

export const STATUS_TONE: Record<string, "ok" | "warn" | "bad" | "cyan" | "dim"> = {
  ready: "cyan", processing: "cyan", awaiting_approval: "warn", approved: "ok", test_approved: "ok",
  published: "ok", rejected: "dim", partial: "warn", failed: "bad", blocked: "bad",
};

export function parseStatus(raw: unknown): ChikuStatus {
  const b = obj(raw);
  const bridge = obj(b.bridge);
  const tail = obj(b.tailscale);
  const mode = str(b.publish_mode);
  return {
    assistant: bool(obj(b.assistant).running),
    bridge: { running: bool(bridge.running), detail: str(bridge.detail), url: str(bridge.url) },
    tailscale: { running: bool(tail.serve_running), detail: str(tail.detail), url: str(tail.url) },
    telegram: bool(obj(b.telegram).connected),
    publishMode: mode === "test" || mode === "live" ? mode : "unknown",
  };
}

export function parseJob(raw: unknown): ChikuJob {
  const j = obj(raw);
  const product = obj(j.product);
  const approval = obj(j.approval);
  const music = obj(j.music);
  const urls: Record<string, string> = {};
  for (const [k, v] of Object.entries(obj(j.urls))) if (str(v)) urls[k] = str(v);
  return {
    id: str(j.job_id),
    productName: str(product.name),
    price: num(product.price_inr),
    sizes: Array.isArray(product.sizes) ? strs(product.sizes).join(", ") : str(product.sizes),
    productUrl: str(product.url),
    status: str(j.status) || "unknown",
    platforms: strs(j.platforms),
    createdAt: str(j.created_at),
    approvalId: str(approval.id),
    approvalState: str(approval.state),
    urls,
    error: str(j.error),
    musicChosen: str(music.chosen),
    musicReason: str(music.reason),
    mode: str(j.mode),
    pinComment: str(j.pin_comment),
    brief: parseBrief(j.brief),
  };
}

export function parseBrief(raw: unknown): ChikuBrief | null {
  const b = obj(raw);
  if (!str(b.brief_id)) return null;
  return {
    briefId: str(b.brief_id), jobId: str(b.job_id), revision: num(b.revision) ?? 1,
    status: str(b.status), feedback: str(b.feedback), product: str(b.product),
  };
}

/** Briefs written for Chiku that have no reel yet (waiting, or expired). */
export function parseWaitingBriefs(raw: unknown): ChikuBrief[] {
  const list = obj(raw).briefs;
  return Array.isArray(list) ? list.map(parseBrief).filter((b): b is ChikuBrief => b !== null) : [];
}

export function parseJobs(raw: unknown): ChikuJob[] {
  const list = obj(raw).jobs;
  return Array.isArray(list) ? list.map(parseJob).filter((j) => j.id) : [];
}

const PLATFORMS = ["instagram", "facebook", "youtube"];

export function parseDetail(raw: unknown): ChikuJobDetail {
  const d = obj(raw);
  const result = obj(d.result);
  const holder = obj(result.platforms);
  const comments: ChikuComment[] = [];
  const stories: ChikuStory[] = [];
  for (const p of PLATFORMS) {
    const entry = obj(holder[p] ?? result[p]);
    const c = obj(entry.comment);
    const text = str(c.comment_text);
    if (text || str(c.comment_id)) {
      comments.push({ platform: p, id: str(c.comment_id), text, status: str(c.status), pin: str(c.pin_comment) || str(entry.pin_comment) });
    }
    const s = obj(entry.story);
    if (str(s.status) || str(s.reason)) stories.push({ platform: p, status: str(s.status), reason: str(s.reason) });
  }
  return {
    ...parseJob(raw),
    captionInstagram: str(d.caption_instagram),
    captionFacebook: str(d.caption_facebook),
    firstComment: str(d.first_comment),
    goesPublic: (Array.isArray(d.goes_public) ? d.goes_public : []).map((w) => ({ label: str(obj(w).label), text: str(obj(w).text) })),
    finalVideo: str(d.final_video),
    comments, stories,
    result: d.result ?? null,
    job: d.job ?? null,
  };
}

export function parseMusic(raw: unknown): ChikuMusic {
  const m = obj(raw);
  const groups = (Array.isArray(m.groups) ? m.groups : []).map((g) => {
    const o = obj(g);
    const tracks = strs(o.tracks);
    return { name: str(o.name) || "(top folder)", count: num(o.count) ?? tracks.length, tracks };
  });
  const jobs = (Array.isArray(m.jobs) ? m.jobs : []).map((x) => {
    const o = obj(x);
    const s = obj(o.suggested);
    return { jobId: str(o.job_id), type: str(s.type), mood: str(s.mood), keywords: strs(s.keywords), chosen: str(o.chosen), why: str(o.why) };
  }).filter((j) => j.jobId);
  return { folder: str(m.folder), total: num(m.total) ?? groups.reduce((n, g) => n + g.count, 0), groups, jobs };
}

export const jobUrl = (id: string) => `/api/chiku/jobs/${encodeURIComponent(id)}`;
export const reshuffleUrl = (id: string) => `${jobUrl(id)}/reshuffle`;

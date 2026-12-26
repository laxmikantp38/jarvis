/** Content Studio: the documents the server sends, and the wizard's own steps and rules. */

export interface StudioAsset {
  id: string;
  brand: string;
  brand_name: string;
  kind: "video" | "image";
  title: string;
  product_title: string;
  product_url: string;
  status: string;
  caption: string;
  created_at: string;
  url: string;
  published: Record<string, string>;
  errors: Record<string, string>;
  notes: string[];
  provider: string;
  /** How a video was made: "motion-edit" or "template" (edited photos), "nvidia-cosmos" or
   * "higgsfield-seedance" (AI footage), or empty. */
  generator: string;
}

export interface BrandKit {
  key: string;
  name: string;
  site: string;
  tagline: string;
  voice: string;
  audience: string;
  hashtags: string[];
  colours: { primary: string; secondary: string; background: string; ink: string };
  has_logo: boolean;
  has_end_card: boolean;
  platforms: string[];
}

export interface StudioDoc {
  project: string;
  workspaces: { key: string; name: string; brand: string }[];
  videos: StudioAsset[];
  images: StudioAsset[];
  brands: BrandKit[];
  makers: { animates: boolean; higgsfield?: string };
}

export interface CatalogueDoc {
  brand: string;
  total: number;
  products: { url: string; title: string; image?: string }[];
}

export interface ProductDoc {
  url: string;
  title: string;
  price: string;
  category: string;
  description: string;
  images: string[];
  /** The style the product suggests: lookbook for garments, flatlay for everything else. */
  style?: string;
}

/** Which engine a video would be made with, and what it would cost him. */
export interface EngineDoc {
  engine: "free" | "nvidia" | "higgsfield";
  label: string;
  usd: number;
}

export type Style = "" | "lookbook" | "flatlay";
export const STYLE_LABEL: Record<string, string> = { lookbook: "Lookbook (model, full look to close-ups)", flatlay: "Flat-lay (item on a surface, pan and push-in)" };

export interface Scene {
  id: number;
  caption: string;
  seconds: string;
  prompt: string;
}

export interface Wizard {
  project: string;
  productUrl: string;
  productTitle: string;
  title: string;
  concept: string;
  scenes: Scene[];
  voiceover: string;
  endCard: string;
  /** Empty until he picks one: then the product's own suggestion is used. */
  style: Style;
  /** The voice id the script is spoken in: empty for the saved voice, NO_VOICE to leave it unspoken. */
  voice: string;
  voiceLabel: string;
  /** A track name from the music library, NO_MUSIC, or empty for a random track. */
  music: string;
}

export const STEPS = ["Product", "Concept & Storyboard", "Script", "Review & Send"] as const;
export const MAX_SCENES = 8;
export const MAX_TOTAL_SECONDS = 90;
export const FORMAT = "9:16 vertical (Reels and Shorts)";
export const NO_VOICE = "none";
export const NO_MUSIC = "none";

export const blankScene = (id: number): Scene => ({ id, caption: "", seconds: "3", prompt: "" });

export const emptyWizard = (project = ""): Wizard => ({
  project, productUrl: "", productTitle: "", title: "", concept: "", scenes: [blankScene(1)], voiceover: "", endCard: "", style: "",
  voice: "", voiceLabel: "", music: "",
});

export const totalSeconds = (scenes: Scene[]): number =>
  scenes.reduce((sum, s) => sum + (Number.isFinite(Number(s.seconds)) ? Number(s.seconds) : 0), 0);

export function moveScene(scenes: Scene[], index: number, by: -1 | 1): Scene[] {
  const to = index + by;
  if (to < 0 || to >= scenes.length) return scenes;
  const next = scenes.slice();
  [next[index], next[to]] = [next[to], next[index]];
  return next;
}

/** What blocks leaving this step, as a sentence; empty when it can go on. The server checks again. */
export function stepProblem(step: number, w: Wizard): string {
  if (step === 0) {
    if (!w.project) return "Choose the workspace this video is for.";
    if (!w.productUrl) return "Pick the product the video is about.";
  }
  if (step === 1) {
    if (!w.scenes.length) return "Add at least one scene.";
    for (const [i, s] of w.scenes.entries()) {
      if (!s.caption.trim()) return `Scene ${i + 1} needs a caption.`;
      const seconds = Number(s.seconds);
      if (!Number.isFinite(seconds) || seconds < 1 || seconds > 15) return `Scene ${i + 1}: between 1 and 15 seconds.`;
    }
    const total = totalSeconds(w.scenes);
    if (total > MAX_TOTAL_SECONDS) return `The scenes add up to ${total} seconds; keep it to ${MAX_TOTAL_SECONDS} or less for Reels and Shorts.`;
  }
  return "";
}

export const firstProblem = (w: Wizard): string => stepProblem(0, w) || stepProblem(1, w);

export function payloadOf(w: Wizard): Record<string, unknown> {
  return {
    project: w.project,
    product_url: w.productUrl,
    title: w.title.trim() || w.productTitle,
    concept: w.concept.trim(),
    scenes: w.scenes.map((s) => ({ caption: s.caption.trim(), seconds: Number(s.seconds), prompt: s.prompt.trim() })),
    voiceover: w.voiceover.trim(),
    end_card: w.endCard.trim(),
    ...(w.style ? { style: w.style } : {}),
    ...(w.voice && w.voiceover.trim() ? { voice: w.voice } : {}),
    ...(w.music ? { music: w.music } : {}),
  };
}

/** A track's name without its file extension. */
export const trackLabel = (name: string): string => name.replace(/\.[a-z0-9]+$/i, "");

export const voiceText = (w: Wizard): string =>
  !w.voiceover.trim() || w.voice === NO_VOICE ? "No voiceover" : w.voice ? w.voiceLabel || w.voice : "Default voice";

export const musicText = (music: string): string =>
  music === NO_MUSIC ? "No music" : music ? trackLabel(music) : "Random from the library";

export const musicUrl = (name: string): string => `/api/studio/music/${encodeURIComponent(name)}`;

export const STATUS_TONE: Record<string, string> = {
  draft: "dim", queued: "warn", published: "ok", partial: "warn", failed: "bad", rejected: "dim",
};

/** Whether the asset can still go live or be turned down: only a draft or queued one, or a failed one to retry. */
export const canAct = (status: string): boolean => !["published", "rejected"].includes(status);

export const studioUrl = (project: string): string => `/api/studio?project=${encodeURIComponent(project)}`;
export const catalogueUrl = (brand: string, q: string, offset: number): string =>
  `/api/studio/products?brand=${encodeURIComponent(brand)}&q=${encodeURIComponent(q)}&offset=${offset}`;
export const engineUrl = (brand: string, url: string, style: string): string =>
  `/api/studio/engine?brand=${encodeURIComponent(brand)}&url=${encodeURIComponent(url)}&style=${encodeURIComponent(style)}`;
export const productUrl = (brand: string, url: string): string =>
  `/api/studio/product?brand=${encodeURIComponent(brand)}&url=${encodeURIComponent(url)}`;

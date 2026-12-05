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
  /** How a video was made: "template" (edited stills), "nvidia-cosmos" (AI footage) or empty. */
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
  makers: { animates: boolean };
}

export interface CatalogueDoc {
  brand: string;
  total: number;
  products: { url: string; title: string }[];
}

export interface ProductDoc {
  url: string;
  title: string;
  price: string;
  category: string;
  description: string;
  images: string[];
}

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
}

export const STEPS = ["Product", "Concept & Storyboard", "Script", "Review & Send"] as const;
export const MAX_SCENES = 8;
export const MAX_TOTAL_SECONDS = 90;
export const FORMAT = "9:16 vertical (Reels and Shorts)";

export const blankScene = (id: number): Scene => ({ id, caption: "", seconds: "3", prompt: "" });

export const emptyWizard = (project = ""): Wizard => ({
  project, productUrl: "", productTitle: "", title: "", concept: "", scenes: [blankScene(1)], voiceover: "", endCard: "",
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
  };
}

export const STATUS_TONE: Record<string, string> = {
  draft: "dim", queued: "warn", published: "ok", partial: "warn", failed: "bad", rejected: "dim",
};

/** Whether the asset can still go live or be turned down: only a draft or queued one, or a failed one to retry. */
export const canAct = (status: string): boolean => !["published", "rejected"].includes(status);

export const studioUrl = (project: string): string => `/api/studio?project=${encodeURIComponent(project)}`;
export const catalogueUrl = (brand: string, q: string, offset: number): string =>
  `/api/studio/products?brand=${encodeURIComponent(brand)}&q=${encodeURIComponent(q)}&offset=${offset}`;
export const productUrl = (brand: string, url: string): string =>
  `/api/studio/product?brand=${encodeURIComponent(brand)}&url=${encodeURIComponent(url)}`;

/**
 * The scene background's animation, in the view-box units of the picture it sits on: the ceiling ring with
 * travelling light, twinkling city windows, neon pulses running along the painted cabin edges and rails,
 * a slow floor shimmer, screen glow flicker and two layers of drifting dust. Everything is precomputed;
 * a frame only reads arrays.
 */
import { drawRing, seeded } from "./draw";
import type { RingSpec } from "./draw";

type Rect = [number, number, number, number];

export interface PathSpec {
  /** x, y pairs, measured on the art. */
  pts: number[];
  colour: string;
  /** Pulses per second along the path (negative runs backwards). */
  speed: number;
  /** Number of pulses on the path at once. */
  pulses?: number;
}

export interface BgSpec {
  vw: number;
  vh: number;
  seed: number;
  ceiling: RingSpec[];
  /** Window areas where the city lights twinkle. */
  windows: Rect[];
  paths: PathSpec[];
  /** The floor band the shimmer crosses. */
  floor: Rect;
  /** Screens that glow and flicker (those not covered by a working-state animation). */
  glows: Rect[];
  dust: { far: number; near: number };
}

interface Light {
  x: number;
  y: number;
  phase: number;
  speed: number;
  warm: number;
}

interface Dust {
  x: number;
  y: number;
  r: number;
  vy: number;
  sway: number;
  phase: number;
}

export interface Bg {
  spec: BgSpec;
  lights: Light[];
  far: Dust[];
  near: Dust[];
  /** Cumulative length of each path's segments. */
  cum: Float32Array[];
  total: number[];
  turns: number[];
  floorGrad: CanvasGradient | null;
  floorFor: CanvasRenderingContext2D | null;
}

export const LIGHTS_MAX = 70;

export function makeBg(spec: BgSpec): Bg {
  const rnd = seeded(spec.seed);
  const lights: Light[] = [];
  for (let i = 0; i < LIGHTS_MAX; i++) {
    const w = spec.windows[i % spec.windows.length];
    lights.push({ x: w[0] + rnd() * w[2], y: w[1] + rnd() * w[3], phase: rnd() * 6.28, speed: 0.6 + rnd() * 2.2, warm: rnd() });
  }
  const dust = (n: number, slow: number): Dust[] =>
    Array.from({ length: n }, () => ({ x: rnd(), y: rnd(), r: 0.5 + rnd() * 1.1, vy: slow * (0.6 + rnd() * 0.8), sway: 0.004 + rnd() * 0.012, phase: rnd() * 6.28 }));
  const cum = spec.paths.map((p) => {
    const n = p.pts.length / 2;
    const c = new Float32Array(n);
    for (let i = 1; i < n; i++) c[i] = c[i - 1] + Math.hypot(p.pts[i * 2] - p.pts[i * 2 - 2], p.pts[i * 2 + 1] - p.pts[i * 2 - 1]);
    return c;
  });
  return {
    spec, lights, far: dust(spec.dust.far, 0.006), near: dust(spec.dust.near, 0.018), cum, total: cum.map((c) => c[c.length - 1]),
    turns: spec.ceiling.map(() => 0), floorGrad: null, floorFor: null,
  };
}

/** The point at distance `d` along a path, written into `out` (no allocation). */
export function pointAt(spec: PathSpec, cum: Float32Array, d: number, out: { x: number; y: number }): void {
  let i = 1;
  while (i < cum.length - 1 && cum[i] < d) i++;
  const seg = cum[i] - cum[i - 1] || 1;
  const f = Math.min(1, Math.max(0, (d - cum[i - 1]) / seg));
  out.x = spec.pts[i * 2 - 2] + (spec.pts[i * 2] - spec.pts[i * 2 - 2]) * f;
  out.y = spec.pts[i * 2 - 1] + (spec.pts[i * 2 + 1] - spec.pts[i * 2 - 1]) * f;
}

const scratch = { x: 0, y: 0 };
const scratch2 = { x: 0, y: 0 };

/** The layers behind the hologram. `clock` (ms) and `dt` are already scaled by the scene's eased speed. */
export function drawBgBack(ctx: CanvasRenderingContext2D, bg: Bg, clock: number, dt: number, q: number, px: number): void {
  const s = bg.spec;
  const rate = 1; // the caller applies the speed to `clock` and `dt`, so phases stay continuous
  const t = clock / 1000;
  // Ceiling ring(s): segments of light travelling round, and a slow pulse.
  s.ceiling.forEach((r, i) => {
    bg.turns[i] += (dt / 1000 / Math.abs(r.seconds)) * rate * (r.seconds < 0 ? -1 : 1);
    drawRing(ctx, r, bg.turns[i], 0.55 + 0.4 * (0.5 + 0.5 * Math.sin(t * 1.3 + i)));
  });
  // City lights.
  const n = Math.max(12, Math.floor(LIGHTS_MAX * q));
  for (let i = 0; i < n; i++) {
    const l = bg.lights[i];
    const v = Math.sin(t * l.speed * rate * 0.6 + l.phase);
    if (v < 0.35) continue;
    const a = (v - 0.35) / 0.65;
    ctx.fillStyle = l.warm > 0.66 ? `rgba(255,215,150,${(a * 0.9).toFixed(2)})` : l.warm > 0.33 ? `rgba(190,160,255,${(a * 0.85).toFixed(2)})` : `rgba(150,235,255,${(a * 0.85).toFixed(2)})`;
    ctx.fillRect(l.x, l.y, 1.6 / px, 1.6 / px);
  }
  // Screen glow flicker.
  for (let i = 0; i < s.glows.length; i++) {
    const g = s.glows[i];
    const f = 0.5 + 0.5 * Math.sin(t * 7.3 + i * 2.1) * Math.sin(t * 2.9 + i);
    ctx.fillStyle = `rgba(140,225,255,${(0.04 + 0.1 * f).toFixed(3)})`;
    ctx.fillRect(g[0], g[1], g[2], g[3]);
  }
  // Neon pulses along the painted edges and rails.
  ctx.lineCap = "round";
  for (let i = 0; i < s.paths.length; i++) {
    const p = s.paths[i];
    const total = bg.total[i];
    const pulses = p.pulses ?? 2;
    for (let k = 0; k < pulses; k++) {
      const f = (((t * p.speed * rate * 0.2 + k / pulses) % 1) + 1) % 1;
      const d = f * total;
      pointAt(p, bg.cum[i], d, scratch);
      pointAt(p, bg.cum[i], Math.max(0, d - total * 0.06), scratch2);
      ctx.strokeStyle = `rgba(${p.colour},0.28)`;
      ctx.lineWidth = 7 / px;
      ctx.beginPath();
      ctx.moveTo(scratch2.x, scratch2.y);
      ctx.lineTo(scratch.x, scratch.y);
      ctx.stroke();
      ctx.strokeStyle = `rgba(${p.colour},0.95)`;
      ctx.lineWidth = 2.2 / px;
      ctx.stroke();
    }
  }
  // Floor reflection shimmer: a soft band sweeping across, then resting.
  const f = s.floor;
  const cycle = 11 / rate;
  const prog = (t % cycle) / cycle;
  if (prog < 0.6) {
    if (bg.floorFor !== ctx || !bg.floorGrad) {
      const g = ctx.createLinearGradient(-90, 0, 90, 0);
      g.addColorStop(0, "rgba(140,220,255,0)");
      g.addColorStop(0.5, "rgba(170,235,255,0.16)");
      g.addColorStop(1, "rgba(140,220,255,0)");
      bg.floorGrad = g;
      bg.floorFor = ctx;
    }
    const x = f[0] - 120 + (prog / 0.6) * (f[2] + 240);
    ctx.save();
    ctx.translate(x, 0);
    ctx.fillStyle = bg.floorGrad;
    ctx.fillRect(-90, f[1], 180, f[3]);
    ctx.restore();
  }
}

/** Dust in two layers (slow and far, quicker and near) so the scene reads as having depth. Draws in pixels of the canvas. */
export function drawDust(ctx: CanvasRenderingContext2D, bg: Bg, w: number, h: number, clock: number, dt: number, q: number): void {
  const rate = 1;
  const now = clock;
  const k = Math.max(w, h) / 760;
  for (const [layer, alpha, size] of [[bg.far, 0.35, 0.8], [bg.near, 0.6, 1.5]] as const) {
    const n = Math.min(layer.length, Math.max(6, Math.floor(layer.length * q)));
    for (let i = 0; i < n; i++) {
      const d = layer[i];
      d.y -= (d.vy * rate * dt) / 1000;
      if (d.y < -0.02) d.y = 1.02;
      const x = (d.x + Math.sin(now / 5000 + d.phase) * d.sway) * w;
      const a = alpha * (0.5 + 0.5 * Math.sin(now / 1800 + d.phase));
      ctx.fillStyle = `rgba(190,235,255,${a.toFixed(2)})`;
      ctx.fillRect(x, d.y * h, d.r * size * k * 1.2, d.r * size * k * 1.2);
    }
  }
}

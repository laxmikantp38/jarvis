/** The core's listening-state overlays: eyes, scan ring, waveform ring, rising beam, panel data, burst and pulse. */
import { seeded } from "./draw";
import type { GlobeShape } from "./draw";

/** The glowing eyes of the helmet: they breathe on a cycle, and burn at full brightness when a command is at work. */
export function drawEyes(ctx: CanvasRenderingContext2D, eyes: { x: number; y: number; r: number }[], now: number, periodMs: number, full: boolean): void {
  const a = full ? 1 : 0.3 + 0.45 * (0.5 + 0.5 * Math.sin((now / periodMs) * Math.PI * 2));
  ctx.save();
  ctx.globalCompositeOperation = "lighter";
  for (const e of eyes) {
    const g = ctx.createRadialGradient(e.x, e.y, 0, e.x, e.y, e.r);
    g.addColorStop(0, `rgba(190,245,255,${(0.85 * a).toFixed(3)})`);
    g.addColorStop(0.4, `rgba(60,200,255,${(0.45 * a).toFixed(3)})`);
    g.addColorStop(1, "rgba(0,150,255,0)");
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(e.x, e.y, e.r, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.restore();
}

/** A bright ring that sweeps up and down the sphere (a triangle wave in `phase` turns), clipped to the sphere. */
export function drawScan(ctx: CanvasRenderingContext2D, globe: GlobeShape, phase: number, px: number): void {
  const frac = ((phase % 1) + 1) % 1;
  const tri = 1 - Math.abs(frac * 2 - 1);
  const dy = (tri * 2 - 1) * globe.r * 0.82;
  const rx = Math.sqrt(globe.r * globe.r - dy * dy);
  ctx.save();
  ctx.beginPath();
  ctx.arc(globe.cx, globe.cy, globe.r, 0, Math.PI * 2);
  ctx.clip();
  for (const [w, a] of [[7, 0.14], [2.4, 0.85]] as const) {
    ctx.strokeStyle = `rgba(150,240,255,${a})`;
    ctx.lineWidth = w / px;
    ctx.beginPath();
    ctx.ellipse(globe.cx, globe.cy + dy, rx, rx * 0.16, 0, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.restore();
}

export interface WaveSpec {
  cx: number;
  cy: number;
  r: number;
  /** Largest wobble in view units. */
  amp: number;
}

/** The circular audio-style waveform around the globe. `energy` scales the wobble; `t` is wave time in seconds. */
export function drawWave(ctx: CanvasRenderingContext2D, wave: WaveSpec, t: number, energy: number, px: number): void {
  const N = 120;
  for (const [w, a] of [[5, 0.16], [1.8, 0.85]] as const) {
    ctx.strokeStyle = `rgba(120,230,255,${a})`;
    ctx.lineWidth = w / px;
    ctx.beginPath();
    for (let i = 0; i <= N; i++) {
      const th = (i / N) * Math.PI * 2;
      const wob = 0.5 * Math.sin(3 * th + t * 1.7) + 0.3 * Math.sin(5 * th - t * 2.4) + 0.2 * Math.sin(9 * th + t * 3.3);
      const r = wave.r + wave.amp * energy * wob;
      const x = wave.cx + Math.cos(th) * r;
      const y = wave.cy + Math.sin(th) * r;
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.closePath();
    ctx.stroke();
  }
}

export interface BeamSpec {
  x: number;
  /** Bottom (the platform) and top (inside the globe), in view units. */
  y0: number;
  y1: number;
  spread: number;
}

export interface Streak {
  dx: number;
  p: number;
  speed: number;
}

export function makeStreaks(count: number, seed: number): Streak[] {
  const rnd = seeded(seed);
  return Array.from({ length: count }, () => ({ dx: rnd() * 2 - 1, p: rnd(), speed: 0.1 + rnd() * 0.1 }));
}

/** Light rising from the platform into the globe, as short streaks that fade in and out. */
export function drawBeam(ctx: CanvasRenderingContext2D, beam: BeamSpec, streaks: Streak[], dt: number, rate: number, px: number): void {
  ctx.save();
  ctx.lineCap = "round";
  ctx.lineWidth = 1.6 / px;
  for (const s of streaks) {
    s.p += (s.speed * rate * dt) / 1000;
    if (s.p > 1) s.p -= 1;
    const y = beam.y0 + (beam.y1 - beam.y0) * s.p;
    const x = beam.x + s.dx * beam.spread * (1 - 0.45 * s.p);
    const len = (10 + 4 * rate) / px;
    ctx.strokeStyle = `rgba(150,240,255,${(Math.sin(s.p * Math.PI) * 0.8).toFixed(3)})`;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x, y + len);
    ctx.stroke();
  }
  ctx.restore();
}

/** Scrolling lines of data in the holographic side panels (rectangles in view units). `scroll` is in view units. */
export function drawPanels(ctx: CanvasRenderingContext2D, panels: [number, number, number, number][], scroll: number): void {
  const gap = 5;
  panels.forEach(([x, y, w, h], pi) => {
    ctx.save();
    ctx.beginPath();
    ctx.rect(x, y, w, h);
    ctx.clip();
    const rows = Math.ceil(h / gap) + 1;
    const shift = scroll % gap;
    const base = Math.floor(scroll / gap);
    for (let k = 0; k < rows; k++) {
      const id = base + (rows - k) + pi * 7;
      const len = w * (0.3 + ((id * 37) % 60) / 100);
      ctx.fillStyle = `rgba(130,235,255,${(0.4 + ((id * 13) % 5) * 0.1).toFixed(2)})`;
      ctx.fillRect(x + 3, y + k * gap + shift, Math.min(len, w - 6), 1.4);
    }
    ctx.restore();
  });
}

interface CoreRing {
  cx: number;
  cy: number;
  r: number;
}

/** Energy burst: an expanding bright ring from the core when a command is sent. t runs 0..1. */
export function drawBurst(ctx: CanvasRenderingContext2D, core: CoreRing, t: number, px: number): void {
  const e = 1 - (1 - t) ** 2;
  ctx.save();
  ctx.strokeStyle = `rgba(190,248,255,${(1 - t).toFixed(3)})`;
  ctx.lineWidth = (5 * (1 - t) + 1.5) / px;
  ctx.beginPath();
  ctx.arc(core.cx, core.cy, core.r * (0.25 + 1.6 * e), 0, Math.PI * 2);
  ctx.stroke();
  ctx.strokeStyle = `rgba(90,210,255,${(0.6 * (1 - t)).toFixed(3)})`;
  ctx.lineWidth = 10 / px;
  ctx.beginPath();
  ctx.arc(core.cx, core.cy, core.r * (0.2 + 1.35 * e), 0, Math.PI * 2);
  ctx.stroke();
  ctx.restore();
}

/** One bright pulse of light over the core when a reply is done. t runs 0..1. */
export function drawDone(ctx: CanvasRenderingContext2D, core: CoreRing, t: number): void {
  const a = Math.sin(Math.min(1, t) * Math.PI);
  const g = ctx.createRadialGradient(core.cx, core.cy, 0, core.cx, core.cy, core.r * 1.5);
  g.addColorStop(0, `rgba(210,250,255,${(0.6 * a).toFixed(3)})`);
  g.addColorStop(0.5, `rgba(80,210,255,${(0.3 * a).toFixed(3)})`);
  g.addColorStop(1, "rgba(0,150,255,0)");
  ctx.save();
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.arc(core.cx, core.cy, core.r * 1.5, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

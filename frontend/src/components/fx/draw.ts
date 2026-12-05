/** Canvas drawing for the core's overlay: drifting motes, the globe's longitude lines and the dashed rings. */

export interface Mote {
  x: number;
  y: number;
  r: number;
  speed: number;
  sway: number;
  phase: number;
  warm: boolean;
}

/** A tiny deterministic generator, so the motes start the same on every visit and in tests. */
export function seeded(seed: number) {
  let s = seed;
  return () => {
    s = (s * 1664525 + 1013904223) % 4294967296;
    return s / 4294967296;
  };
}

export function makeMotes(count: number, seed: number): Mote[] {
  const rnd = seeded(seed);
  return Array.from({ length: count }, () => ({
    x: rnd(), y: rnd(), r: 0.6 + rnd() * 1.4, speed: 0.004 + rnd() * 0.008, sway: 0.01 + rnd() * 0.02, phase: rnd() * 6.28, warm: rnd() > 0.82,
  }));
}

/** Slow upward drift with a gentle sway and twinkle. `dt` is in milliseconds. */
export function drawMotes(ctx: CanvasRenderingContext2D, w: number, h: number, now: number, dt: number, motes: Mote[], rate = 1): void {
  const k = Math.max(w, h) / 760;
  for (const m of motes) {
    m.y -= (m.speed * rate * dt) / 1000;
    if (m.y < -0.02) m.y = 1.02;
    const x = (m.x + Math.sin(now / 4000 + m.phase) * m.sway) * w;
    const a = 0.25 + 0.35 * (0.5 + 0.5 * Math.sin(now / 1500 + m.phase));
    ctx.beginPath();
    ctx.arc(x, m.y * h, m.r * k * 1.2, 0, Math.PI * 2);
    ctx.fillStyle = m.warm ? `rgba(255,190,120,${a.toFixed(3)})` : `rgba(120,225,255,${a.toFixed(3)})`;
    ctx.fill();
  }
}

export interface GlobeShape {
  /** The sphere in view-box units. */
  cx: number;
  cy: number;
  r: number;
  /** A circle left clear (the helmet), in the same units. */
  hole: { cx: number; cy: number; r: number };
}

const MERIDIANS = 12;

/** Longitude lines as if the painted globe turned once every `turnSeconds`. Draws in view-box units (the caller scales). */
export function drawGlobe(ctx: CanvasRenderingContext2D, shape: GlobeShape, turn: number, px: number): void {
  ctx.save();
  ctx.beginPath();
  ctx.arc(shape.cx, shape.cy, shape.r, 0, Math.PI * 2);
  ctx.arc(shape.hole.cx, shape.hole.cy, shape.hole.r, 0, Math.PI * 2);
  ctx.clip("evenodd");
  ctx.lineWidth = 1.5 / px;
  for (let i = 0; i < MERIDIANS; i++) {
    const lon = turn + (i * Math.PI * 2) / MERIDIANS;
    const front = Math.cos(lon);
    if (front <= 0.03) continue;
    ctx.strokeStyle = `rgba(110,225,255,${(0.34 * front).toFixed(3)})`;
    ctx.beginPath();
    for (let lat = -80; lat <= 80; lat += 10) {
      const phi = (lat * Math.PI) / 180;
      const x = shape.cx + shape.r * Math.cos(phi) * Math.sin(lon);
      const y = shape.cy - shape.r * Math.sin(phi);
      if (lat === -80) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
  }
  ctx.strokeStyle = "rgba(110,225,255,0.16)";
  for (const lat of [-60, -30, 0, 30, 60]) {
    const phi = (lat * Math.PI) / 180;
    const y = shape.cy - shape.r * Math.sin(phi);
    const half = shape.r * Math.cos(phi);
    ctx.beginPath();
    ctx.moveTo(shape.cx - half, y);
    ctx.lineTo(shape.cx + half, y);
    ctx.stroke();
  }
  ctx.restore();
}

export interface RingSpec {
  cx: number;
  cy: number;
  rx: number;
  ry: number;
  /** Seconds per turn at idle; a negative number turns the other way. */
  seconds: number;
  colour: string;
  /** Stroke width in view-box units. */
  w: number;
  /** Dash pattern in percent of the ring's length (drawn, gap, drawn, ...). */
  dash?: number[];
}

export const DEFAULT_DASH = [20, 7, 5, 7, 11, 50];

/** Ellipse circumference (Ramanujan). */
export function perimeter(rx: number, ry: number): number {
  const h = ((rx - ry) / (rx + ry)) ** 2;
  return Math.PI * (rx + ry) * (1 + (3 * h) / (10 + Math.sqrt(4 - 3 * h)));
}

/** One dashed ring, a faint wide stroke under a bright thin one. `turn` is the ring's progress in turns. */
export function drawRing(ctx: CanvasRenderingContext2D, s: RingSpec, turn: number, alpha: number): void {
  const len = perimeter(s.rx, s.ry);
  ctx.setLineDash((s.dash ?? DEFAULT_DASH).map((v) => (v * len) / 100));
  ctx.lineDashOffset = -(turn % 1) * len;
  ctx.lineCap = "round";
  ctx.strokeStyle = s.colour;
  ctx.beginPath();
  ctx.ellipse(s.cx, s.cy, s.rx, s.ry, 0, 0, Math.PI * 2);
  ctx.globalAlpha = alpha * 0.28;
  ctx.lineWidth = s.w * 2.6;
  ctx.stroke();
  ctx.globalAlpha = alpha * 0.95;
  ctx.lineWidth = s.w;
  ctx.stroke();
  ctx.globalAlpha = 1;
}

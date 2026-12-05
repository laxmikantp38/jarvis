/** The centre hologram's extra layers: orbiting nodes, halo rings, the beam column, the particle swirl, a hex shimmer and electric arcs. */
import { perimeter, seeded } from "./draw";
import type { GlobeShape } from "./draw";
import type { BeamSpec } from "./draw2";

export interface OrbitSpec {
  cx: number;
  cy: number;
  /** The core's own radius: the orbits, halos and swirl are sized from it. */
  r: number;
}

interface Node {
  /** Radius factor, tilt (rad), flatness, speed (turns/s) and phase. */
  k: number;
  tilt: number;
  flat: number;
  speed: number;
  phase: number;
  colour: string;
}

const NODES: Node[] = [
  { k: 1.2, tilt: -0.35, flat: 0.32, speed: 0.11, phase: 0, colour: "150,240,255" },
  { k: 1.32, tilt: 0.5, flat: 0.28, speed: -0.085, phase: 2.1, colour: "190,160,255" },
  { k: 1.44, tilt: -0.9, flat: 0.4, speed: 0.065, phase: 4.2, colour: "120,255,215" },
  { k: 1.26, tilt: 1.15, flat: 0.3, speed: -0.13, phase: 5.4, colour: "255,200,150" },
];

const TRAIL = 9;

export interface Aux {
  swirl: { a: number; p: number; up: number; spin: number; size: number }[];
  hex: Float32Array;
  hexCount: number;
  hexSize: number;
  /** Electric arcs: 3 arcs of SEG+1 points (x, y), re-rolled a few times a second. */
  arcs: Float32Array;
  arcRoll: number;
  rnd: () => number;
}

export const SWIRL_MAX = 90;
const SEG = 8;
const HEX_UNIT = Array.from({ length: 6 }, (_, i) => [Math.cos((i * Math.PI) / 3), Math.sin((i * Math.PI) / 3)] as const);

export function makeAux(globe: GlobeShape, seed: number): Aux {
  const rnd = seeded(seed + 101);
  const size = Math.max(7, globe.r * 0.075);
  const w = size * 1.5;
  const h = size * Math.sqrt(3);
  const cells: number[] = [];
  for (let col = -Math.ceil(globe.r / w); col <= Math.ceil(globe.r / w); col++) {
    for (let row = -Math.ceil(globe.r / h); row <= Math.ceil(globe.r / h); row++) {
      const x = col * w;
      const y = row * h + (col % 2 ? h / 2 : 0);
      if (x * x + y * y < globe.r * globe.r * 0.92) cells.push(globe.cx + x, globe.cy + y);
    }
  }
  return {
    swirl: Array.from({ length: SWIRL_MAX }, () => ({ a: rnd() * 6.28, p: rnd(), up: 0.07 + rnd() * 0.08, spin: 0.5 + rnd() * 0.9, size: 0.7 + rnd() * 1.1 })),
    hex: Float32Array.from(cells),
    hexCount: cells.length / 2,
    hexSize: size,
    arcs: new Float32Array(3 * (SEG + 1) * 2),
    arcRoll: 0,
    rnd,
  };
}

/** 3 to 4 glowing nodes circling the core on tilted ellipses, each with a faint trail. Angles come from `t` (seconds). */
export function drawOrbits(ctx: CanvasRenderingContext2D, o: OrbitSpec, t: number, inten: number, px: number): void {
  ctx.save();
  ctx.translate(o.cx, o.cy);
  for (const n of NODES) {
    const rx = o.r * n.k;
    const ry = rx * n.flat;
    const cr = Math.cos(n.tilt);
    const sr = Math.sin(n.tilt);
    for (let i = TRAIL; i >= 0; i--) {
      const a = (t * n.speed + n.phase) * Math.PI * 2 - (i * 0.07) * Math.sign(n.speed);
      const ex = Math.cos(a) * rx;
      const ey = Math.sin(a) * ry;
      const x = ex * cr - ey * sr;
      const y = ex * sr + ey * cr;
      const f = 1 - i / (TRAIL + 1);
      const behind = Math.sin(a) < 0 ? 0.55 : 1;
      ctx.fillStyle = `rgba(${n.colour},${(f * f * 0.75 * inten * behind).toFixed(3)})`;
      ctx.beginPath();
      ctx.arc(x, y, (i === 0 ? 3.2 : 1.6 * f + 0.6) / px, 0, Math.PI * 2);
      ctx.fill();
      if (i === 0) {
        ctx.fillStyle = `rgba(${n.colour},${(0.22 * inten * behind).toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(x, y, 8 / px, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }
  ctx.restore();
}

/**
 * Two thin halo rings outside the sphere on different tilts: one dashed, one carrying travelling pulses of light.
 * `turn` is in turns.
 */
export function drawHalos(ctx: CanvasRenderingContext2D, o: OrbitSpec, turn: number, inten: number, px: number): void {
  ctx.save();
  ctx.translate(o.cx, o.cy);
  ctx.lineCap = "round";
  for (let i = 0; i < HALOS.length; i++) {
    const r = HALOS[i];
    const rx = o.r * r.rx;
    const ry = o.r * r.ry;
    const len = perimeter(rx, ry);
    for (let k = 0; k < r.pattern.length; k++) r.scaled[k] = (r.pattern[k] * len) / 100;
    ctx.setLineDash(r.scaled);
    ctx.lineDashOffset = -(((turn * r.dir) % 1) * len);
    ctx.strokeStyle = r.stroke(inten);
    ctx.lineWidth = r.w / px;
    ctx.beginPath();
    ctx.ellipse(0, 0, rx, ry, r.rot, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.setLineDash([]);
  ctx.restore();
}

const DASHED = [6, 4, 6, 4, 6, 4, 6, 4, 6, 4, 6, 40];
const PULSES = [4, 46, 2, 46, 2, 0];
/** One dashed halo and one carrying pulses of light, outside the sphere on different tilts. */
const HALOS = [
  { rx: 1.55, ry: 0.5, rot: -0.32, pattern: DASHED, scaled: DASHED.map(() => 0), dir: 1, w: 1.5, stroke: (i: number) => `rgba(130,230,255,${(0.55 * i).toFixed(2)})` },
  { rx: 1.72, ry: 0.4, rot: 0.42, pattern: PULSES, scaled: PULSES.map(() => 0), dir: -1, w: 2.2, stroke: (i: number) => `rgba(200,170,255,${(0.95 * i).toFixed(2)})` },
];

/** A vertical light column from the platform to the globe, with an energy band flowing up it about every 1.5 s. */
export function drawColumn(ctx: CanvasRenderingContext2D, beam: BeamSpec, t: number, rate: number, inten: number): void {
  const top = beam.y1;
  const h = beam.y0 - beam.y1;
  const w = beam.spread * 0.5;
  ctx.save();
  ctx.fillStyle = `rgba(110,215,255,${(0.07 * inten).toFixed(3)})`;
  ctx.fillRect(beam.x - w, top, w * 2, h);
  ctx.fillStyle = `rgba(190,245,255,${(0.1 * inten).toFixed(3)})`;
  ctx.fillRect(beam.x - w * 0.25, top, w * 0.5, h);
  const period = 1.5 / rate;
  for (let i = 0; i < 3; i++) {
    const p = (((t / period) + i / 3) % 1);
    const y = beam.y0 - p * h;
    const a = Math.sin(p * Math.PI) * 0.5 * inten;
    ctx.fillStyle = `rgba(170,240,255,${a.toFixed(3)})`;
    ctx.fillRect(beam.x - w, y - h * 0.035, w * 2, h * 0.07);
    ctx.fillStyle = `rgba(230,252,255,${(a * 0.9).toFixed(3)})`;
    ctx.fillRect(beam.x - w * 0.5, y - h * 0.008, w, h * 0.016);
  }
  ctx.restore();
}

/** Particles spiralling up from the platform round the globe. `share` of the budget is drawn (the governor and the state set it). */
export function drawSwirl(ctx: CanvasRenderingContext2D, aux: Aux, beam: BeamSpec, o: OrbitSpec, dt: number, rate: number, share: number, px: number): void {
  const n = Math.max(8, Math.floor(SWIRL_MAX * share));
  const h = beam.y0 - beam.y1;
  for (let i = 0; i < n; i++) {
    const s = aux.swirl[i];
    s.p += (s.up * rate * dt) / 1000;
    if (s.p > 1) s.p -= 1;
    s.a += (s.spin * rate * dt) / 1000;
    const rho = o.r * (0.22 + 0.95 * Math.sin(Math.min(1, s.p) * Math.PI * 0.5));
    const x = beam.x + Math.cos(s.a) * rho;
    const y = beam.y0 - s.p * h + Math.sin(s.a) * rho * 0.22;
    const front = Math.sin(s.a) > 0 ? 1 : 0.5;
    ctx.fillStyle = `rgba(150,238,255,${(Math.sin(s.p * Math.PI) * 0.85 * front).toFixed(3)})`;
    ctx.fillRect(x, y, (s.size * 1.6) / px, (s.size * 1.6) / px);
  }
}

const HEX_EVERY_MS = 5000;
const HEX_SWEEP_MS = 1700;

/** A faint hex-grid shimmer that washes across the sphere surface every ~5 s (faster with `rate`). */
export function drawHex(ctx: CanvasRenderingContext2D, globe: GlobeShape, aux: Aux, now: number, rate: number, px: number): void {
  const cycle = HEX_EVERY_MS / rate;
  const prog = ((now % cycle) / (HEX_SWEEP_MS / rate));
  if (prog > 1) return;
  const front = globe.cx - globe.r + prog * globe.r * 2.3;
  const band = globe.r * 0.2;
  ctx.save();
  ctx.beginPath();
  ctx.arc(globe.cx, globe.cy, globe.r, 0, Math.PI * 2);
  ctx.clip();
  ctx.strokeStyle = `rgba(150,238,255,${(0.5 * Math.sin(Math.min(1, prog) * Math.PI)).toFixed(3)})`;
  ctx.lineWidth = 1.1 / px;
  ctx.beginPath();
  const s = aux.hexSize * 0.92;
  for (let i = 0; i < aux.hexCount; i++) {
    const x = aux.hex[i * 2];
    if (Math.abs(x - front) > band) continue;
    const y = aux.hex[i * 2 + 1];
    ctx.moveTo(x + HEX_UNIT[5][0] * s, y + HEX_UNIT[5][1] * s);
    for (let k = 0; k < 6; k++) ctx.lineTo(x + HEX_UNIT[k][0] * s, y + HEX_UNIT[k][1] * s);
  }
  ctx.stroke();
  ctx.restore();
}

const ARC_ROLL_MS = 70;

/**
 * Short electric arcs between the sphere and the platform rings (command state only). Three jagged
 * lines, re-rolled about 14 times a second into a reused buffer.
 */
export function drawArcs(ctx: CanvasRenderingContext2D, aux: Aux, beam: BeamSpec, platformRx: number, now: number, px: number): void {
  if (now - aux.arcRoll > ARC_ROLL_MS) {
    aux.arcRoll = now;
    for (let a = 0; a < 3; a++) {
      const x0 = beam.x + (aux.rnd() * 2 - 1) * beam.spread * 0.6;
      const y0 = beam.y1 + (beam.y0 - beam.y1) * 0.2;
      const x1 = beam.x + (aux.rnd() * 2 - 1) * platformRx * 0.85;
      const y1 = beam.y0;
      for (let i = 0; i <= SEG; i++) {
        const f = i / SEG;
        const j = i === 0 || i === SEG ? 0 : (aux.rnd() - 0.5) * 2 * beam.spread * 0.35;
        const o = (a * (SEG + 1) + i) * 2;
        aux.arcs[o] = x0 + (x1 - x0) * f + j;
        aux.arcs[o + 1] = y0 + (y1 - y0) * f + j * 0.3;
      }
    }
  }
  ctx.save();
  ctx.lineJoin = "round";
  for (const [w, a, c] of [[6, 0.22, "90,210,255"], [1.6, 0.95, "225,250,255"]] as const) {
    ctx.strokeStyle = `rgba(${c},${a})`;
    ctx.lineWidth = w / px;
    ctx.beginPath();
    for (let arc = 0; arc < 3; arc++) {
      for (let i = 0; i <= SEG; i++) {
        const o = (arc * (SEG + 1) + i) * 2;
        if (i === 0) ctx.moveTo(aux.arcs[o], aux.arcs[o + 1]);
        else ctx.lineTo(aux.arcs[o], aux.arcs[o + 1]);
      }
    }
    ctx.stroke();
  }
  ctx.restore();
}

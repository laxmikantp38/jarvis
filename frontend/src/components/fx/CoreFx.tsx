import { useMemo, useRef } from "react";
import type { RefObject } from "react";
import { useAnyEmployeeWorking, useCoreState } from "../../lib/core";
import { liveLevel, useVoicePhase } from "../../lib/voiceState";
import { VOICE_COLOURS, useVoiceLiveState, voiceNow } from "../../lib/useHandsFree";
import type { VoiceLiveState } from "../../lib/useHandsFree";
import { useMotion } from "../../lib/motion";
import { CORE_RATE, bgRateOf, easeTo, isCommand } from "../../lib/stateMap";
import type { CoreState } from "../../lib/stateMap";
import { useCanvasLoop } from "./canvas";
import { drawGlobe, drawMotes, drawRing, makeMotes } from "./draw";
import type { GlobeShape, RingSpec } from "./draw";
import { drawBeam, drawBurst, drawDone, drawEyes, drawPanels, drawScan, drawWave, makeStreaks } from "./draw2";
import { drawArcs, drawColumn, drawHalos, drawHex, drawOrbits, drawSwirl, makeAux } from "./draw3";
import type { OrbitSpec } from "./draw3";
import { drawBgBack, drawDust, makeBg } from "./bg";
import type { BgSpec } from "./bg";
import { qualityNow } from "./quality";
import type { BeamSpec, WaveSpec } from "./draw2";

export interface CoreShape {
  vw: number;
  vh: number;
  glow: { cx: number; cy: number; r: number };
  rings: RingSpec[];
  globe: GlobeShape;
  /** The core's centre and radius, for the burst and the completion pulse. */
  core: { cx: number; cy: number; r: number };
  /** The helmet's eyes (centre and glow radius). */
  eyes: { x: number; y: number; r: number }[];
  wave: WaveSpec;
  beam: BeamSpec;
  /** What the orbiting nodes, halo rings and the swirl are sized from. */
  orbit: OrbitSpec;
  /** Half-width of the platform ring the electric arcs land on. */
  arcRx: number;
  /** The scene background drawn under the hologram, when the canvas covers a whole picture. */
  bg?: BgSpec;
  /** The holographic side panels that scroll data lines, when the art has them. */
  panels?: [number, number, number, number][];
  /** Drifting motes over the whole box. */
  motes: { count: number; seed: number };
  /** Canvas pixel ratio cap (a big box draws at 1). */
  dpr?: number;
}

/** Seconds for the globe grid to turn once at the old listening speed (idle runs at 0.4 of it). */
const GLOBE_TURN_S = 26;
/** Seconds for the scan ring to go up and down once at that speed. */
const SCAN_S = 3.5;
/** The eyes and glow breathe once in this many milliseconds of the core's own clock. */
const BREATH_MS = 2500;
const BURST_MS = 1000;
const DONE_MS = 1000;

/** How bright the rings are: a recording or a spoken reply follows the real level. */
export function ringAlpha(core: CoreState, level: number, driven = false): number {
  if (driven) return 0.7 + level * 0.3;
  return isCommand(core) ? 0.95 : 0.6;
}

/** How much the waveform ring moves: the real level when there is one, a gentle synthetic wave otherwise. */
export function waveEnergy(core: CoreState, level: number, driven: boolean, clock: number): number {
  if (driven) return 0.35 + level * 2.2;
  if (core === "thinking") return 1.4;
  if (core === "working") return 1.15;
  return 0.5 + 0.15 * Math.sin(clock / 1100);
}

/** The voice states that recolour the centrepiece; in every other state it shows the art's own cyan. */
const VOICE_TINTED = new Set<VoiceLiveState>(["speaking", "thinking", "muted"]);

/** The centrepiece's colour (`--voice-colour`): green speaking, orange thinking, pink-red muted, cyan otherwise. */
export function coreColour(voice: VoiceLiveState): string {
  return VOICE_TINTED.has(voice) ? VOICE_COLOURS[voice] : VOICE_COLOURS.listening;
}

/** The centrepiece's `--voice-level`: the smoothed loudness while the voice speaks, 0 otherwise. */
export function coreLevel(voice: VoiceLiveState, level: number): string {
  return voice === "speaking" ? level.toFixed(3) : "0";
}

/**
 * The canvas's tint for the service voice: green (#20d98a) speaking, brighter with the voice; orange (#ff6b00)
 * thinking; pink-red (#ff3366) muted; the art's own cyan otherwise. A CSS filter over the canvas and glow,
 * so the design is untouched in every other state.
 */
export function coreTint(voice: VoiceLiveState): string {
  switch (voice) {
    case "muted": return "hue-rotate(150deg) saturate(1.6) brightness(1.05)";
    case "speaking": return "hue-rotate(-40deg) saturate(1.5) brightness(calc(1 + var(--voice-level, 0) * 0.5))";
    case "thinking": return "hue-rotate(190deg) saturate(1.8)";
    default: return "none";
  }
}

/**
 * The core's animation over the painted art. Idle it runs slowly and gently (0.4x); while the chief is busy
 * (a running job, a command in flight, the mic recording, a reply speaking) it runs fast, with a burst on
 * send and a pulse when done. Every speed is one multiplier eased over about 0.8 s and applied to a shared
 * clock (dt x speed), so phases never jump. One canvas, redrawn from the shared frame loop.
 * With animations off only the voice colour is shown (no motion), and nothing at all in the other states.
 */
export function CoreFx({ shape }: { shape: CoreShape }) {
  const motion = useMotion();
  const voice = useVoiceLiveState();
  const vars = useRef<HTMLDivElement>(null);
  if (!motion && !VOICE_TINTED.has(voice)) return null;
  return (
    <div ref={vars} data-fx="core-voice" data-voice={voice} className="contents" style={{ ["--voice-colour" as string]: coreColour(voice) }}>
      <CoreTint shape={shape} voice={voice} />
      {motion && <CoreInner shape={shape} vars={vars} />}
    </div>
  );
}

/** A wash of the voice colour over the painted helmet and circle, under the canvas (index.css `.fx-core-tint`). */
function CoreTint({ shape, voice }: { shape: CoreShape; voice: VoiceLiveState }) {
  const { vw, vh, glow } = shape;
  return (
    <div
      aria-hidden
      data-fx="core-tint"
      data-voice={voice}
      className="fx-core-tint pointer-events-none absolute"
      style={{
        left: `${((glow.cx - glow.r) / vw) * 100}%`,
        top: `${((glow.cy - glow.r) / vh) * 100}%`,
        width: `${((glow.r * 2) / vw) * 100}%`,
        height: `${((glow.r * 2) / vh) * 100}%`,
      }}
    />
  );
}

function CoreInner({ shape, vars }: { shape: CoreShape; vars: RefObject<HTMLDivElement> }) {
  const core = useCoreState();
  const working = useAnyEmployeeWorking();
  const mic = useVoicePhase() === "listening";
  const voice = useVoiceLiveState();
  const root = useRef<HTMLDivElement>(null);
  const glowEl = useRef<HTMLDivElement>(null);
  const live = useRef({
    core, mic, working, voice, level: 0, prev: core, burstAt: -1e9, doneAt: -1e9, rate: CORE_RATE[core], bgRate: bgRateOf(core, working),
    clock: 0, bgClock: 0, globe: 0, scan: 0, wave: 0, panels: 0, halo: 0, rings: shape.rings.map(() => 0),
  });
  live.current.core = core;
  live.current.mic = mic;
  live.current.working = working;
  live.current.voice = voice;
  const motes = useMemo(() => makeMotes(shape.motes.count, shape.motes.seed), [shape.motes.count, shape.motes.seed]);
  const streaks = useMemo(() => makeStreaks(22, shape.motes.seed + 3), [shape.motes.seed]);
  const aux = useMemo(() => makeAux(shape.globe, shape.motes.seed), [shape]);
  const bg = useMemo(() => (shape.bg ? makeBg(shape.bg) : null), [shape.bg]);
  const canvas = useCanvasLoop((ctx, w, h, now, dt) => {
    const st = live.current;
    const command = isCommand(st.core);
    if (st.prev !== st.core) {
      if (st.prev === "idle") st.burstAt = now;
      else if (st.core === "idle") st.doneAt = now;
      st.prev = st.core;
    }
    // One eased speed per layer, applied to its own clock: phases stay continuous when the speed changes.
    st.rate = easeTo(st.rate, CORE_RATE[st.core], dt);
    st.bgRate = easeTo(st.bgRate, bgRateOf(st.core, st.working), dt);
    const dts = dt * st.rate;
    const dtb = dt * st.bgRate;
    st.clock += dts;
    st.bgClock += dtb;
    const spoken = st.voice === "speaking"; // the service's own voice, on the PC speaker
    const driven = st.mic || st.core === "speaking" || spoken;
    st.level = driven ? st.level * 0.7 + (spoken ? voiceNow().level : liveLevel()) * 0.3 : 0;
    root.current?.style.setProperty("--lvl", st.level.toFixed(3));
    vars.current?.style.setProperty("--voice-level", coreLevel(st.voice, st.level));
    const k = dts / 1000;
    st.globe += (k / GLOBE_TURN_S) * Math.PI * 2;
    st.scan += k / SCAN_S;
    st.wave += k;
    st.panels += k * 12;
    st.halo += k * 0.05;
    const inten = command ? 1 : 0.6;
    const q = qualityNow();
    const share = (command ? 1 : 0.6) * q;
    const breath = 0.5 + 0.5 * Math.sin((st.clock / BREATH_MS) * Math.PI * 2);
    if (glowEl.current) {
      glowEl.current.style.opacity = (driven ? 0.4 + st.level * 0.6 : (command ? 0.4 : 0.3) + 0.45 * breath).toFixed(3);
      glowEl.current.style.transform = `scale(${(driven ? 0.98 + st.level * 0.1 : 0.96 + 0.08 * breath).toFixed(3)})`;
    }
    const sx = w / shape.vw;
    const sy = h / shape.vh;
    const px = (sx + sy) / 2;
    ctx.save();
    ctx.scale(sx, sy);
    if (bg) drawBgBack(ctx, bg, st.bgClock, dtb, q, px);
    if (shape.panels) drawPanels(ctx, shape.panels, st.panels);
    drawGlobe(ctx, shape.globe, st.globe, px);
    drawHex(ctx, shape.globe, aux, st.clock, 1, px);
    drawScan(ctx, shape.globe, st.scan, px);
    drawEyes(ctx, shape.eyes, st.clock, BREATH_MS, command);
    const alpha = ringAlpha(st.core, st.level, driven);
    // The first ring is the circle round the helmet: while the voice speaks its radius pulses with the level.
    const grow = spoken ? 1 + st.level * 0.06 : 1;
    shape.rings.forEach((r, i) => {
      st.rings[i] += (k / Math.abs(r.seconds)) * (r.seconds < 0 ? -1 : 1);
      const ring = i === 0 && grow !== 1 ? { ...r, rx: r.rx * grow, ry: r.ry * grow } : r;
      drawRing(ctx, ring, st.rings[i], alpha * (0.86 + 0.14 * Math.sin(st.clock / 650 + i * 1.3)));
    });
    drawColumn(ctx, shape.beam, st.clock / 1000, 1, inten);
    drawBeam(ctx, shape.beam, streaks, dts, 1, px);
    drawSwirl(ctx, aux, shape.beam, shape.orbit, dts, 1, share, px);
    drawHalos(ctx, shape.orbit, st.halo, inten, px);
    drawOrbits(ctx, shape.orbit, st.clock / 1000, inten, px);
    if (command) drawArcs(ctx, aux, shape.beam, shape.arcRx, now, px);
    drawWave(ctx, shape.wave, st.wave, waveEnergy(st.core, st.level, driven, st.clock), px);
    const burst = (now - st.burstAt) / BURST_MS;
    if (burst >= 0 && burst < 1) drawBurst(ctx, shape.core, burst, px);
    const done = (now - st.doneAt) / DONE_MS;
    if (done >= 0 && done < 1) drawDone(ctx, shape.core, done);
    ctx.restore();
    drawMotes(ctx, w, h, st.clock, dts, motes, 1);
    if (bg) drawDust(ctx, bg, w, h, st.bgClock, dtb, q);
  }, 20, shape.dpr);
  const { vw, vh, glow } = shape;
  return (
    <div ref={root} aria-hidden data-fx="core" data-core={core} data-mic={mic ? "1" : "0"} data-voice={voice} style={{ filter: coreTint(voice) }} className="fx-core pointer-events-none absolute inset-0">
      <div
        ref={glowEl}
        className="fx-glow absolute rounded-full"
        style={{
          left: `${((glow.cx - glow.r) / vw) * 100}%`,
          top: `${((glow.cy - glow.r) / vh) * 100}%`,
          width: `${((glow.r * 2) / vw) * 100}%`,
          height: `${((glow.r * 2) / vh) * 100}%`,
          background: "radial-gradient(circle, rgba(60,200,255,0.34) 0%, rgba(0,150,255,0.16) 45%, rgba(0,150,255,0) 72%)",
        }}
      />
      <canvas ref={canvas} className="absolute inset-0 h-full w-full" />
    </div>
  );
}

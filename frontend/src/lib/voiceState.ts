/**
 * What the command bar is doing right now, for the core and the waveform to show: the microphone is
 * recording (listening), a command is in flight (thinking), or a reply is being played (speaking).
 * The levels come from real Web Audio analysers; with no analyser the level is 0, never invented.
 */
import { useSyncExternalStore } from "react";

export type VoicePhase = "idle" | "listening" | "thinking" | "speaking";

let listening = false;
let inflight = 0;
let speaking = false;
let micNode: AnalyserNode | null = null;
let outNode: AnalyserNode | null = null;
const listeners = new Set<() => void>();

const publish = () => listeners.forEach((l) => l());

export function phaseOf(): VoicePhase {
  if (listening) return "listening";
  if (speaking) return "speaking";
  if (inflight > 0) return "thinking";
  return "idle";
}

export function setListening(on: boolean): void {
  if (listening === on) return;
  listening = on;
  publish();
}

export function setSpeaking(on: boolean): void {
  if (speaking === on) return;
  speaking = on;
  publish();
}

export function beginInflight(): void {
  inflight += 1;
  publish();
}

export function endInflight(): void {
  inflight = Math.max(0, inflight - 1);
  publish();
}

export function setMicAnalyser(node: AnalyserNode | null): void {
  micNode = node;
}

/** Clears the output analyser only if it is still the one given (a newer clip may have replaced it). */
export function setOutAnalyser(node: AnalyserNode | null, only?: AnalyserNode): void {
  if (only && outNode !== only) return;
  outNode = node;
}

export function resetVoice(): void {
  listening = false;
  speaking = false;
  inflight = 0;
  micNode = null;
  outNode = null;
  publish();
}

function subscribe(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** True while a reply (or any spoken line) is playing. */
export function isSpeaking(): boolean {
  return speaking;
}

/** Called on every change of the voice state; returns the unsubscribe. */
export function onVoiceChange(fn: () => void): () => void {
  return subscribe(fn);
}

export function useVoicePhase(): VoicePhase {
  return useSyncExternalStore(subscribe, phaseOf, () => "idle" as VoicePhase);
}

/** Loudness 0..1 of a signal, from time-domain bytes (128 is silence). */
export function rmsOf(bytes: ArrayLike<number>): number {
  if (!bytes.length) return 0;
  let sum = 0;
  for (let i = 0; i < bytes.length; i++) {
    const v = (bytes[i] - 128) / 128;
    sum += v * v;
  }
  return Math.min(1, Math.sqrt(sum / bytes.length) * 3);
}

/** The level of one analyser; 0 when there is none. */
export function levelOf(node: Pick<AnalyserNode, "fftSize" | "getByteTimeDomainData"> | null): number {
  if (!node) return 0;
  const bytes = new Uint8Array(node.fftSize);
  node.getByteTimeDomainData(bytes);
  return rmsOf(bytes);
}

/** `count` bar heights 0..1 from an analyser's frequency bins (the voice band, low to high). */
export function barLevels(node: Pick<AnalyserNode, "frequencyBinCount" | "getByteFrequencyData"> | null, count: number): number[] {
  const out = new Array<number>(count).fill(0);
  if (!node) return out;
  const bins = new Uint8Array(node.frequencyBinCount);
  node.getByteFrequencyData(bins);
  const usable = Math.max(count, Math.floor(bins.length * 0.6));
  for (let i = 0; i < count; i++) {
    const from = Math.floor((i / count) * usable);
    const to = Math.max(from + 1, Math.floor(((i + 1) / count) * usable));
    let sum = 0;
    for (let j = from; j < to; j++) sum += bins[j] ?? 0;
    out[i] = Math.min(1, sum / (to - from) / 200);
  }
  return out;
}

/** The analyser that matters for the current phase. */
export function activeAnalyser(): AnalyserNode | null {
  const phase = phaseOf();
  return phase === "listening" ? micNode : phase === "speaking" ? outNode : null;
}

/** Live level now: the microphone while recording, the output while a reply plays. */
export function liveLevel(): number {
  return levelOf(activeAnalyser());
}

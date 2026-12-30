import { useEffect, useRef } from "react";
import type { CSSProperties } from "react";
import { at } from "../../pages/office/seats";
import type { System } from "../../pages/office/seats";
import { beatOf } from "../../lib/pace";
import { onFrame, useMotion } from "../../lib/motion";
import { voiceNow } from "../../lib/useHandsFree";

/**
 * A mouth that speaks: the lower lip and the jaw are the same picture of the face once more, moved down as far as
 * the voice is loud at that moment, with the inside of the mouth behind them. It follows what is really heard
 * (`voice.state` carries the loudness), so it closes in every pause.
 */
export interface MouthSpec {
  /** The line between the lips, left to right, in the head picture's pixels. */
  lips: [number, number][];
  /** Under the chin. */
  chin: number;
  /** How far the jaw drops at the loudest. */
  drop: number;
  /** Around the lips, as much of the cheeks as moves with the jaw. */
  cheek?: number;
  /** The opening's middle, to the right of the lips' middle; a turned face opens on its near side. */
  shift?: number;
  /** The picture shows the teeth already: only the dark opens below them. */
  smiling?: boolean;
}
const MOUTHS: Record<System, Record<string, MouthSpec>> = {
  // On the design itself: `from` is where the picture lies on it.
  windows: { assistant: { lips: [[1241.5, 599.4], [1247.5, 600.6], [1253.5, 600.8], [1259, 599.8], [1264, 598]], chin: 622, drop: 5, cheek: 3, shift: 1, smiling: true } },
  mac: { assistant: { lips: [[48.5, 87.2], [55, 88.5], [62, 88.7], [69, 87.6], [76, 85.4]], chin: 108, drop: 6.5 } },
};
const CHEEK = 9;
/** Quieter than this is a pause between words; from FULL on the mouth is as open as it gets. */
const QUIET = 0.12;
const FULL = 0.6;
const SYLLABLES_PER_S = 4.6;

/** How open the mouth is, 0..1, for a loudness 0..1 at a moment (seconds). */
export function openness(level: number, t: number): number {
  const loud = Math.max(0, Math.min(1, (level - QUIET) / (FULL - QUIET)));
  if (!loud) return 0;
  // The loudness comes ten times a second; the syllables in between are made here, never quite regular.
  const syllable = Math.abs(Math.sin(Math.PI * SYLLABLES_PER_S * t + 0.8 * Math.sin(2.3 * t)));
  return (0.45 + 0.55 * loud) * (0.18 + 0.82 * syllable);
}

export function Mouth({ system, memberKey, picture, size, from = [0, 0] }: { system: System; memberKey: string; picture: string; size: [number, number]; from?: number[] }) {
  const drawn = MOUTHS[system][memberKey];
  const spec = drawn && { ...drawn, chin: drawn.chin - from[1], lips: drawn.lips.map(([x, y]): [number, number] => [x - from[0], y - from[1]]) };
  return spec ? <Speaking spec={spec} picture={picture} size={size} /> : null;
}

export function Speaking({ spec, picture, size }: { spec: MouthSpec; picture: string; size: [number, number] }) {
  const box = useRef<HTMLDivElement>(null);
  const motion = useMotion();

  useEffect(() => {
    if (!motion) return;
    let [beat, open] = [-1, 0];
    return onFrame((now) => {
      if (beatOf(now) === beat) return; // drawn in the same picture as everything else that moves
      beat = beatOf(now);
      const wanted = openness(voiceNow().level, now / 1000);
      open += (wanted - open) * 0.7;
      box.current?.style.setProperty("--open", open < 0.03 ? "0" : open.toFixed(2));
    });
  }, [motion]);

  if (!motion) return null;
  const { lips, chin, drop, cheek = CHEEK, shift = 0, smiling } = spec;
  const [first, last] = [lips[0], lips[lips.length - 1]];
  const [left, right] = [first[0] - cheek, last[0] + cheek];
  const top = Math.min(...lips.map((p) => p[1]));
  const [w, h] = [right - left, chin - top];
  const px = (x: number, y: number) => `${(x - left).toFixed(1)}px ${(y - top).toFixed(1)}px`;
  const jaw = [px(left, first[1]), ...lips.map((p) => px(p[0], p[1])), px(right, last[1]), `${w}px ${h}px`, `0px ${h}px`].join(", ");
  const fade = "radial-gradient(ellipse 33% 92% at 50% 8%, #000 58%, transparent 100%)";
  const tilt = Math.atan2(last[1] - first[1], last[0] - first[0]);
  const width = (last[0] - first[0]) * 0.6;
  const [cx, cy] = [(first[0] + last[0]) / 2 + shift, lips[2][1]];
  return (
    <div ref={box} data-life="mouth" className="absolute inset-0" style={{ "--open": 0, "--drop": `${drop}px` } as CSSProperties}>
      <span className="life-mouth absolute" style={{ ...at([cx - width / 2, cy - 0.4, width, drop + 1.5]), rotate: `${tilt.toFixed(3)}rad`, ...(smiling ? { background: "linear-gradient(#5b2226, #2a0a0d)" } : {}) }} />
      <span className="life-jaw absolute" style={{ ...at([left, top, w, h]), backgroundImage: `url(${picture})`, backgroundSize: `${size[0]}px ${size[1]}px`, backgroundPosition: `${-left}px ${-top}px`, clipPath: `polygon(${jaw})`, WebkitMaskImage: fade, maskImage: fade }} />
    </div>
  );
}

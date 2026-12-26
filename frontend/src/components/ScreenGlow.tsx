import { VOICE_COLOURS, useVoiceLive, voiceKnown } from "../lib/useHandsFree";
import type { VoiceLive } from "../lib/useHandsFree";

export interface Glow {
  colour: string;
  /** 0..1: how strong the edge glow is. */
  strength: number;
  /** A brief flash (the wake word was heard). */
  flash: boolean;
}

/** How strongly each state lights the edge; speaking adds the voice level on top. */
const STRENGTH: Record<VoiceLive["state"], number> = {
  listening: 0.22,
  wake: 0.85,
  thinking: 0.6,
  speaking: 0.45,
  muted: 0.75,
  dnd: 0.7,
  error: 0.7,
  off: 0.35,
};

/** The edge glow for a voice state (pure, so the colours are tested without a browser). */
export function glowOf(voice: VoiceLive): Glow {
  const base = STRENGTH[voice.state];
  const strength = voice.state === "speaking" ? Math.min(1, base + voice.level * 0.55) : base;
  return { colour: VOICE_COLOURS[voice.state], strength, flash: voice.state === "wake" };
}

/** `#rrggbb` with an alpha 0..1, as `#rrggbbaa`. */
export function withAlpha(colour: string, alpha: number): string {
  const a = Math.round(Math.max(0, Math.min(1, alpha)) * 255);
  return `${colour}${a.toString(16).padStart(2, "0")}`;
}

/**
 * A soft glow around the whole window in the voice's colour: faint cyan while listening, pink-red when muted,
 * green pulsing with the voice while speaking. Only a box shadow on one fixed layer that ignores the pointer;
 * the colour eases over a quarter second. Nothing shows until the service has said what the voice is doing.
 */
export function ScreenGlow() {
  const voice = useVoiceLive();
  if (!voiceKnown() || !voice.enabled) return null;
  const glow = glowOf(voice);
  const spread = Math.round(18 + glow.strength * 46);
  return (
    <div
      aria-hidden
      data-testid="screen-glow"
      data-state={voice.state}
      className={`screen-glow pointer-events-none fixed inset-0 z-[60] ${glow.flash ? "screen-glow-flash" : ""}`}
      style={{
        boxShadow: `inset 0 0 ${spread}px ${Math.round(spread / 6)}px ${withAlpha(glow.colour, glow.strength)}`,
        borderColor: withAlpha(glow.colour, glow.strength * 0.8),
      }}
    />
  );
}

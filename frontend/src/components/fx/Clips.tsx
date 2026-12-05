import { useEffect, useRef } from "react";
import { box } from "../../pages/office/geometry";

/**
 * Real motion for the team: short video loops made from the office art itself (image-to-video), one per
 * person and activity, laid exactly over the person's place in the picture. The clip that plays follows the
 * person's real state: at work, thinking, or free. The others wait paused, and the change cross-fades.
 */

export type ClipActivity = "working" | "thinking" | "free";

/** Where each clip sits on the scene art (scene pixels); the clips were made from exactly these crops. */
export const CLIP_RECT: Record<string, [number, number, number, number]> = {
  engineer: [130, 282, 224, 126],
  qa: [806, 282, 224, 126],
  manager: [140, 496, 224, 126],
  producer: [820, 496, 224, 126],
};

/** The clips that exist, per person (files under /assets/studio/clips/<key>-<activity>.mp4). */
export const CLIPS: Record<string, ClipActivity[]> = {
  engineer: ["working"],
};

const MASK = "radial-gradient(ellipse 50% 50% at 50% 50%, #000 78%, transparent 100%)";

export function hasClip(memberKey: string, activity: ClipActivity): boolean {
  return (CLIPS[memberKey] ?? []).includes(activity);
}

export function Clips({ memberKey, activity, show }: { memberKey: string; activity: ClipActivity; show: boolean }) {
  const kinds = CLIPS[memberKey] ?? [];
  const refs = useRef<Partial<Record<ClipActivity, HTMLVideoElement | null>>>({});
  useEffect(() => {
    kinds.forEach((k) => {
      const v = refs.current[k];
      if (!v) return;
      if (show && k === activity) {
        const started = v.play() as Promise<void> | undefined;
        started?.catch(() => undefined);
      }
      else v.pause();
    });
  }, [activity, show, kinds]);
  const r = CLIP_RECT[memberKey];
  if (!r || kinds.length === 0) return null;
  return (
    <div aria-hidden data-fx="clips" className="pointer-events-none absolute" style={{ ...box(...r), WebkitMaskImage: MASK, maskImage: MASK }}>
      {kinds.map((k) => (
        <video
          key={k}
          ref={(el) => { refs.current[k] = el; }}
          data-clip={k}
          src={`/assets/studio/clips/${memberKey}-${k}.mp4`}
          muted
          loop
          playsInline
          preload="auto"
          className="absolute inset-0 h-full w-full object-fill"
          style={{ opacity: show && k === activity ? 1 : 0, transition: "opacity .7s ease" }}
        />
      ))}
    </div>
  );
}

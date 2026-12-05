import { useState } from "react";
import { colourOf } from "../lib/workspaces";

/** The workspace thumbnails cropped from the design (public/assets/studio/design). */
export const BRAND_IMAGE: Record<string, string> = {
  ghumr: "/assets/studio/design/space-ghumr.webp",
  bazaar: "/assets/studio/design/space-bazaar.webp",
  railzy: "/assets/studio/design/space-railzy.webp",
  etu: "/assets/studio/design/space-etu.webp",
};

/** A workspace's logo in a rounded tile; one without art gets a tasteful initial on its own colour. */
export function Brand({ space, name, size = 72 }: { space: string; name: string; size?: number | string }) {
  const [broken, setBroken] = useState(false);
  const src = BRAND_IMAGE[space];
  const colour = colourOf(space);
  const box = { width: size, height: size, borderRadius: typeof size === "number" ? Math.round(size / 6) : "18%" };
  if (src && !broken) {
    return (
      <span className="grid shrink-0 place-items-center overflow-hidden bg-[#0b1a2e] ring-1 ring-cyan/40" style={box}>
        <img src={src} alt={name} onError={() => setBroken(true)} className="h-full w-full object-cover" />
      </span>
    );
  }
  return (
    <span
      aria-label={name}
      className="grid shrink-0 place-items-center font-display font-extrabold text-white ring-1 ring-white/20"
      style={{ ...box, fontSize: typeof size === "number" ? size * 0.42 : "clamp(24px, 4.2vh, 60px)", background: `linear-gradient(145deg, ${colour}, ${colour}55)` }}
    >
      {name.slice(0, 1).toUpperCase()}
    </span>
  );
}

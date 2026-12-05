import type { CSSProperties } from "react";

/** A tinted glass card in one colour (design 07): coloured edge, glow and wash over a solid navy base so text stays readable. */
export function tint(tone: string, strong = false): CSSProperties {
  return {
    borderColor: `${tone}${strong ? "cc" : "88"}`,
    backgroundColor: "#0a1a2e",
    backgroundImage: `linear-gradient(165deg, ${tone}38, ${tone}0d 60%, transparent)`,
    boxShadow: `0 0 24px ${tone}4d, inset 0 0 28px ${tone}1a`,
  };
}

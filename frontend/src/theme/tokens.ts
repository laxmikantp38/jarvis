/** Design tokens from the design boards. Tailwind reads these; so does the emblem. */
export const colours = {
  navy: { 950: "#071321", 900: "#0a1b2e", 800: "#102D49", 700: "#17405f" },
  cyan: { DEFAULT: "#00BFFF", soft: "#7fdcff" },
  violet: { DEFAULT: "#895CFF" },
  ok: "#20D98A",
  warn: "#FFB547",
  bad: "#FF4D5E",
  ink: { DEFAULT: "#F5F8FC", dim: "#94A8BA" },
} as const;

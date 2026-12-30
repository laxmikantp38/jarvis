/** The office's line icons, as the designs draw them. */
const PATHS = {
  mic: "M12 3a3 3 0 013 3v5a3 3 0 01-6 0V6a3 3 0 013-3zM5.5 11a6.5 6.5 0 0013 0M12 17.5V21M9 21h6",
  micOff: "M12 3a3 3 0 013 3v5a3 3 0 01-6 0V6a3 3 0 013-3zM5.5 11a6.5 6.5 0 0013 0M12 17.5V21M9 21h6M4 4l16 16",
  camera: "M3 6.5h12v11H3zM15 10.5l6-3.5v10l-6-3.5",
  cameraOff: "M3 6.5h12v11H3zM15 10.5l6-3.5v10l-6-3.5M3 3l18 18",
  screen: "M3 4h18v12H3zM8 20h8M12 16v4M12 13V7.5M9.5 9.5L12 7l2.5 2.5",
  hand: "M8 12.5V6a1.3 1.3 0 012.6 0v5M10.6 11V4.3a1.3 1.3 0 012.6 0V11M13.2 11V5.5a1.3 1.3 0 012.6 0V12M15.8 12V8.5a1.3 1.3 0 012.6 0V15c0 3.5-2.3 6-5.7 6-2.9 0-4.200-1.300-5.600-3.700L4.900 13.600c-.8-1.500 1-2.600 2-1.400L8 13.600",
  play: "M8 5l11 7-11 7z",
  chat: "M4 5h16v11h-8l-4 3.500V16H4zM8 10.500h.01M12 10.500h.01M16 10.500h.01",
  more: "M5.500 12h.01M12 12h.01M18.500 12h.01",
  stop: "M8 3h8l5 5v8l-5 5H8l-5-5V8zM9 9h6v6H9z",
  power: "M12 3v9M6.3 6.3a8 8 0 1011.4 0",
  gear: "M12 15.200a3.200 3.200 0 100-6.400 3.200 3.200 0 000 6.400zM19.400 13.500l1.600 1.200-1.900 3.300-1.900-.7a7.600 7.600 0 01-2 1.200l-.3 2h-3.800l-.3-2a7.600 7.600 0 01-2-1.200l-1.900.7L5 14.700l1.600-1.200a7.700 7.700 0 010-3L5 9.300 6.900 6l1.900.7a7.600 7.600 0 012-1.200l.3-2h3.800l.3 2a7.600 7.600 0 012 1.200l1.900-.7L21 9.300l-1.600 1.200a7.700 7.700 0 010 3z",
  bell: "M6 16V11a6 6 0 0112 0v5l1.500 2h-15zM10 20.500h4",
  calendar: "M4 5.500h16V20H4zM4 10h16M8 3.500v4M16 3.500v4",
  person: "M12 11a4 4 0 100-8 4 4 0 000 8zM4.500 21c0-4 3.300-6.500 7.500-6.500s7.500 2.500 7.500 6.500",
  exit: "M14 4h5v16h-5M10 8l-4 4 4 4M6 12h9",
  restart: "M20 12a8 8 0 11-2.500-5.800M20 3v5h-5",
  menu: "M4 7h16M4 12h16M4 17h16",
} as const;
export type GlyphName = keyof typeof PATHS;

export function Glyph({ name, size = 28 }: { name: GlyphName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={name === "more" ? 3 : 1.6} strokeLinecap="round" strokeLinejoin="round" aria-hidden className="shrink-0">
      <path d={PATHS[name]} />
    </svg>
  );
}

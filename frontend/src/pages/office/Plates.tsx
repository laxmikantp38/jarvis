import { statusWord } from "../../lib/office";
import type { OfficeMember } from "./data";
import { PLATE, ROOM_SIGN, W, box } from "./geometry";

/** Sizes in scene pixels, as em: the plate's font size is 10 scene pixels. */
const e = (n: number) => `${n / 10}em`;
const FONT = `${(10 / W) * 100}cqw`;
const GLASS = "linear-gradient(180deg, rgba(10,26,51,0.9) 0%, rgba(7,19,42,0.9) 100%)";

/**
 * Each member's live plate, in the dark-glass style: name and title (the picture has no cabin signs), then
 * their state, what they are on and how far along it is. Placed where it covers no face.
 */
export function Plate({ m }: { m: OfficeMember }) {
  const r = PLATE[m.key];
  if (!r) return null;
  const { word, colour } = statusWord(m.key, m.pose);
  return (
    <div
      aria-hidden
      data-testid={`plate-${m.key}`}
      className="pointer-events-none absolute flex flex-col justify-center overflow-hidden rounded-[0.8em] border text-white"
      style={{
        ...box(...r),
        fontSize: FONT,
        padding: `0 ${e(9)}`,
        gap: e(1),
        background: GLASS,
        borderColor: `${m.colour}88`,
        boxShadow: `0 0 ${e(10)} ${m.colour}44, inset 0 0 ${e(12)} rgba(0,191,255,0.1)`,
      }}
    >
      <span className="flex min-w-0 items-center" style={{ gap: e(6) }}>
        <span className="truncate font-display font-bold leading-[1.15]" style={{ fontSize: e(14.5) }}>{m.name}</span>
        <span
          className="ml-auto inline-flex shrink-0 items-center rounded-full font-extrabold tracking-wide"
          style={{ gap: e(3), padding: `${e(1)} ${e(6)}`, fontSize: e(9), background: `${colour}40`, border: `1px solid ${colour}88` }}
        >
          <span className="rounded-full" style={{ width: e(6), height: e(6), background: colour, boxShadow: `0 0 4px ${colour}` }} />
          {word}
        </span>
      </span>
      <span className="truncate leading-[1.2] text-white/80" style={{ fontSize: e(10.5) }}>{m.title}</span>
      <span className="flex min-w-0 items-center" style={{ gap: e(6) }}>
        <span className="truncate leading-[1.2] text-[#bff4ff]" style={{ fontSize: e(10.5) }}>{m.task || "Nothing right now"}</span>
        {m.progress !== null && (
          <>
            <span className="ml-auto block shrink-0 overflow-hidden rounded-full bg-white/15" style={{ width: e(44), height: e(5) }}>
              <span className="block h-full rounded-full" style={{ width: `${m.progress}%`, background: "linear-gradient(90deg,#19d3ff,#7ff0ff)", boxShadow: "0 0 6px #19d3ff" }} />
            </span>
            <span className="shrink-0 font-bold" style={{ fontSize: e(10) }}>{m.progress}%</span>
          </>
        )}
      </span>
    </div>
  );
}

const SIGN_ICON = {
  owner: "M3 8l4 4 5-7 5 7 4-4-2 11H5z",
  meeting: "M9 11a3 3 0 100-6 3 3 0 000 6zM3 20c0-3 3-5 6-5s6 2 6 5M16 5a3 3 0 010 6M17 15c2 .5 4 2 4 5",
};

/** The Owner's Cabin and Meeting Room signs. */
export function RoomSigns() {
  return (
    <>
      {(["owner", "meeting"] as const).map((k) => (
        <div
          key={k}
          aria-hidden
          data-testid={`sign-${k}`}
          className="pointer-events-none absolute flex items-center justify-center rounded-[0.7em] border border-cyan/50 font-display font-semibold text-white"
          style={{ ...box(...ROOM_SIGN[k]), fontSize: FONT, gap: e(7), background: GLASS, boxShadow: "0 0 10px rgba(0,191,255,0.3)" }}
        >
          <svg viewBox="0 0 24 24" fill="none" stroke={k === "owner" ? "#ffd36e" : "#19d3ff"} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" style={{ width: e(17), height: e(17) }}>
            <path d={SIGN_ICON[k]} />
          </svg>
          <span style={{ fontSize: e(14) }}>{k === "owner" ? "Owner's Cabin" : "Meeting Room"}</span>
        </div>
      ))}
    </>
  );
}

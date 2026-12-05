import { Person } from "../../components/Person";
import { artOf, statusWord } from "../../lib/office";
import type { OfficeMember } from "./data";
import { DESK, W, box } from "./geometry";

/**
 * A desk laid over the art for a member the picture has no painted cabin for (the assistant): a dark-glass card in the
 * cabin plates' style with her avatar (initials until a photo is cast), name, title, live status and what she is on.
 */
export function Desk({ m }: { m: OfficeMember }) {
  const d = DESK[m.key];
  if (!d) return null;
  const { word, colour } = statusWord(m.key, m.pose);
  const e = (n: number) => `${n / 10}em`;
  return (
    <div
      aria-hidden
      data-testid={`desk-${m.key}`}
      className="pointer-events-none absolute flex items-center overflow-hidden rounded-[0.9em] border text-white"
      style={{
        ...box(...d),
        fontSize: `${(10 / W) * 100}cqw`,
        gap: e(8),
        padding: `0 ${e(9)}`,
        borderColor: `${m.colour}99`,
        background: "linear-gradient(180deg, rgba(10,26,51,0.92) 0%, rgba(7,19,42,0.92) 100%)",
        boxShadow: `0 0 ${e(14)} ${m.colour}55, inset 0 0 ${e(16)} rgba(0,191,255,0.12)`,
      }}
    >
      <span className="shrink-0 [&>*]:!h-[4.6em] [&>*]:!w-[4.6em] [&>*]:!text-[1.5em]">
        <Person name={m.name} initials={m.initials} colour={m.colour} photo={m.photo || artOf("office", m.key)} size="md" />
      </span>
      <span className="flex min-w-0 flex-1 flex-col" style={{ gap: e(2) }}>
        <span className="truncate font-display font-bold leading-tight" style={{ fontSize: e(12) }}>{m.name}</span>
        <span className="truncate leading-tight text-white/85" style={{ fontSize: e(8.6) }}>{m.title}</span>
        <span className="flex min-w-0 items-center" style={{ gap: e(5), marginTop: e(2) }}>
          <span
            className="inline-flex shrink-0 items-center rounded-full font-extrabold tracking-wide"
            style={{ gap: e(3), padding: `${e(1)} ${e(5)}`, fontSize: e(7.6), background: `${colour}40`, border: `1px solid ${colour}88`, color: "#fff" }}
          >
            <span className="rounded-full" style={{ width: e(5), height: e(5), background: colour, boxShadow: `0 0 4px ${colour}` }} />
            {word}
          </span>
          <span className="truncate text-white/80" style={{ fontSize: e(8) }}>{m.task || "Nothing right now"}</span>
        </span>
      </span>
    </div>
  );
}

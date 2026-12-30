import { useEffect, useState } from "react";
import type { CSSProperties } from "react";
import { createPortal } from "react-dom";
import { Figure, artUrl } from "../../components/fx/Figure";
import { useNow } from "../../lib/clock";
import type { Overview } from "../../lib/types";
import { Logo, lettered } from "./Cards";
import type { Seated } from "./Cards";
import { Glyph } from "./Glyph";
import type { Meeting } from "./meeting";
import { DESIGN_W, PEOPLE } from "./seats";
import type { OfficeSpec, System } from "./seats";

const TALL = 1152;
/** Two rows of seats, the far one behind the near one: where each table's edge is, and how large a head is there. */
const FAR = { table: 530, head: 186 };
const NEAR = { table: 1010, head: 212 };
/** Shown of each person, in heads: down to the chest, where the table hides the rest. */
const SHOWN = 1.72;
const STEP_S = 0.14;

interface Place { who: Seated; x: number; table: number; head: number }

/** The owner in the middle of the far row, the others around the two tables. */
export function places(people: Seated[]): Place[] {
  const far = people.slice(0, Math.ceil(people.length / 2));
  const near = people.slice(far.length);
  const middle = Math.floor(far.length / 2);
  const order = [...far.slice(1, middle + 1), ...far.slice(0, 1), ...far.slice(middle + 1)];
  const row = (line: Seated[], at: typeof FAR, width: number) =>
    line.map((who, i) => ({ who, x: DESIGN_W / 2 + (i - (line.length - 1) / 2) * (width / line.length), ...at }));
  return [...row(order, FAR, 1760), ...row(near, NEAR, 1620)];
}

/** Somebody at the table: they get up in their own cabin, walk here and sit down. */
function Attendee({ place, system, talking, index }: { place: Place; system: System; talking: boolean; index: number }) {
  const f = PEOPLE[system][place.who.key];
  if (!f) return null;
  const k = place.head / f.head[3];
  const low = f.chest ?? f.head[1] + f.head[3] * SHOWN;
  const [left, top] = [place.x - f.neck[0] * k, place.table - low * k];
  const cut = Math.max(0, TALL - low);
  const walk = { "--dx": `${f.neck[0] - f.neck[0] * k - left}px`, "--dy": `${f.neck[1] - f.neck[1] * k - top}px`, "--wait": `${index * STEP_S}s` } as CSSProperties;
  return (
    <div className="meeting-walk absolute" style={{ left, top, ...walk }}>
      <div className="meeting-bob origin-top-left" style={{ width: DESIGN_W, height: TALL, transform: `scale(${k})`, clipPath: `inset(-200px -400px ${cut}px -400px)` }}>
        <Figure system={system} memberKey={place.who.key} talking={talking} />
      </div>
    </div>
  );
}

function Table({ y, office, wide }: { y: number; office: OfficeSpec; wide: number }) {
  return <div aria-hidden className="absolute left-1/2 -translate-x-1/2 rounded-t-[60px]" style={{ top: y, width: wide, height: 124, background: "linear-gradient(180deg,#1b2431,#0a101a 30%,#05080f)", borderTop: `3px solid ${office.accent}`, boxShadow: `0 -2px 26px ${office.accent}66, 0 40px 60px rgba(0,0,0,0.7)` }} />;
}

/** While a meeting is on: the whole screen is the meeting room, with everybody at the table. */
export function MeetingRoom({ meeting, people, system, office, data, speaks, busy, onEnd, onBack }: { meeting: Meeting; people: Seated[]; system: System; office: OfficeSpec; data: Overview; speaks: (key: string) => boolean; busy: boolean; onEnd: () => void; onBack: () => void }) {
  const [size, setSize] = useState({ width: window.innerWidth, height: window.innerHeight });
  useEffect(() => {
    const read = () => setSize({ width: window.innerWidth, height: window.innerHeight });
    const key = (e: KeyboardEvent) => e.key === "Escape" && onBack();
    window.addEventListener("resize", read);
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("resize", read);
      window.removeEventListener("keydown", key);
    };
  }, [onBack]);
  const scale = Math.min(size.width / DESIGN_W, size.height / TALL);
  const minutes = Math.max(0, Math.floor((useNow(data.now) - Date.parse(meeting.started_at)) / 60_000));
  const seats = places(people);
  const button = "flex h-[60px] items-center gap-3 rounded-full px-[30px] text-[22px] font-semibold";
  return createPortal(
    <div role="dialog" aria-modal="true" aria-label="Meeting" data-testid="meeting-room" className="fixed inset-0 z-40 overflow-hidden bg-[#03060f] text-white">
      <img alt="" src={artUrl(system, "scene")} className="absolute inset-0 h-full w-full scale-110 object-cover opacity-45 blur-[9px]" />
      <div className="absolute inset-0" style={{ background: `radial-gradient(ellipse at 50% 30%, ${office.accent}22, rgba(2,5,14,0.75) 75%)` }} />
      <div className="absolute origin-top-left" style={{ left: (size.width - DESIGN_W * scale) / 2, top: (size.height - TALL * scale) / 2, width: DESIGN_W, height: TALL, transform: `scale(${scale})` }}>
        <div className="absolute inset-x-[40px] top-[26px] flex items-center gap-[20px]">
          <Logo logo={data.company?.logo} system={system} height={62} />
          <div>
            <b className="block font-display text-[34px] font-semibold leading-none tracking-[0.06em]">{lettered(data.company?.name || data.name)}</b>
            <h2 className="mt-2 text-[22px] leading-none" style={{ color: office.accent }}>Meeting{meeting.topic ? `: ${meeting.topic}` : ""} &nbsp;•&nbsp; {minutes} min &nbsp;•&nbsp; {people.length} here</h2>
          </div>
          <button type="button" onClick={onBack} className={`${button} ml-auto border border-white/25 bg-[#0b1322]/85 hover:bg-white/10`}><Glyph name="person" size={28} />Back to cabins</button>
          <button type="button" disabled={busy} onClick={onEnd} className={`${button} bg-[#d3202f] hover:bg-[#f02c3c] disabled:opacity-50`}><Glyph name="exit" size={28} />End meeting</button>
        </div>
        {[FAR, NEAR].map((row, line) => (
          <div key={row.table}>
            {seats.filter((s) => s.table === row.table).map((s) => <Attendee key={s.who.key} place={s} system={system} talking={speaks(s.who.key)} index={seats.indexOf(s)} />)}
            <Table y={row.table} office={office} wide={line ? 1980 : 1840} />
            {seats.filter((s) => s.table === row.table).map((s) => (
              <div key={s.who.key} data-testid={`seat-${s.who.key}`} className="absolute w-[330px] -translate-x-1/2 rounded-2xl border bg-[#04101f]/90 px-4 py-[9px] text-center" style={{ left: s.x, top: row.table + 26, borderColor: speaks(s.who.key) ? "#3dffb0" : `${office.accent}77` }}>
                <b className="block truncate font-display text-[25px] font-semibold leading-tight">{s.who.name.split(" ")[0]}</b>
                <span className="block truncate text-[17px] text-[#b9d3e6]">{s.who.title}</span>
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>,
    document.body,
  );
}

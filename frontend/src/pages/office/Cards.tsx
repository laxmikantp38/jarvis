import { statusWord } from "../../lib/office";
import type { Pose } from "../../lib/office";
import { DESIGN_W, OWNER, at } from "./seats";
import type { OfficeSpec, Rect, System } from "./seats";

export interface Seated {
  key: string;
  name: string;
  title: string;
  pose: Pose;
  task: string;
  progress: number | null;
}

/** The mark of the company, or nothing when company.toml names none. */
export function Logo({ logo, system, height }: { logo?: string; system: System; height: number }) {
  if (!logo) return null;
  return <img alt="" draggable={false} src={`/assets/studio/company/${logo}-${system}.webp`} style={{ height }} className="shrink-0" />;
}

/** The designs write the name's A without its bar. */
export const lettered = (name: string) => name.toUpperCase().replace(/A/g, "Λ");

/** The board on the wall, with the company's name as company.toml has it now. */
export function WallSign({ office, system, company }: { office: OfficeSpec; system: System; company?: { name: string; tagline: string; logo?: string } }) {
  if (!company?.name) return null;
  const mac = system === "mac";
  return (
    <div aria-hidden data-testid="company-sign" className={`pointer-events-none absolute flex items-center justify-center ${mac ? "flex-col gap-2" : "gap-4"}`} style={at(office.sign)}>
      <Logo logo={company.logo} system={system} height={mac ? 104 : 86} />
      <span className="min-w-0 text-white">
        <b className="block truncate font-display font-semibold leading-none" style={{ fontSize: mac ? 22 : 40, letterSpacing: "0.06em", maxWidth: mac ? 120 : 200 }}>{lettered(company.name)}</b>
        {!mac && <span className="mt-2 block truncate text-[18px] uppercase leading-none tracking-[0.08em]" style={{ color: office.accent, maxWidth: 200 }}>{company.tagline}</span>}
      </span>
    </div>
  );
}

/** Bars that move beside whoever is speaking. */
export function Wave({ colour }: { colour: string }) {
  return <span className="flex h-[16px] items-end gap-[3px]">{[9, 16, 12, 7].map((v, i) => <i key={i} className="office-wave w-[3px] rounded-full" style={{ height: v, background: colour, animationDelay: `${-i * 0.23}s` }} />)}</span>;
}

/** What they are doing now, in one word. */
function State({ word, colour, talking, tall = false }: { word: string; colour: string; talking: boolean; tall?: boolean }) {
  const c = talking ? "#3dffb0" : colour;
  return (
    <span className={`flex shrink-0 items-center justify-center gap-2 rounded-full border font-semibold leading-none ${tall ? "h-[40px] min-w-[96px] px-4 text-[17px]" : "h-[24px] px-[10px] text-[14px]"}`} style={{ color: c, borderColor: `${c}88`, background: tall ? "#101722" : `${c}1c` }}>
      {talking ? <Wave colour={c} /> : null}{talking ? "Speaking" : word}
    </span>
  );
}

function Dot({ colour }: { colour: string }) {
  return <span className="h-[11px] w-[11px] shrink-0 rounded-full" style={{ background: colour, boxShadow: `0 0 8px ${colour}` }} />;
}

/** "Chief Technical Officer (CTO)" is "CTO" on a small card. */
const short = (title: string) => /\(([A-Z]{2,5})\)/.exec(title)?.[1] ?? title.split(" / ")[0];

/** Who sits here, live: the state's light, the name, and the title, or the job while there is one. */
export function NameCard({ who, system, office, talking, state, edge = 2048 }: { who: Seated; system: System; office: OfficeSpec; talking: boolean; state?: string; edge?: number }) {
  const [x, y, w, h] = office.plate[who.key] as Rect;
  const { word, colour } = statusWord(who.key, who.pose);
  const dot = who.pose === "idle" || who.pose === "completed" ? "#2ee56b" : colour;
  const said = state ?? `${word.charAt(0)}${word.slice(1).toLowerCase()}`;
  const tone = who.pose === "idle" && !state ? "#9fc4d8" : state ? office.accent : colour;
  const plain = who.key === OWNER && who.pose === "idle" && !state && !talking; // nobody needs to read that the owner is idle
  const line = who.task || short(who.title);
  const bar = who.progress !== null && <span className="absolute bottom-0 left-0 h-[3px]" style={{ width: `${who.progress}%`, background: office.accent, boxShadow: `0 0 6px ${office.accent}` }} />;
  const lineStyle = { fontSize: system === "mac" ? 19 : 20, color: who.task ? "#8ff0d0" : system === "mac" ? "#e6e9ee" : "#b9d3e6" };
  if (system === "mac") {
    const [tx, ty, tw, th] = office.cabin[who.key];
    return (
      <div aria-hidden data-testid={`plate-${who.key}`} className="pointer-events-none">
        <div className="absolute rounded-t-[14px] bg-[#131a26] pr-5" style={{ left: x, top: y, height: h - 30, minWidth: w - 100 }}>
          <span className="flex h-full items-center gap-2 pl-[10px]"><Dot colour={dot} /><b className="font-display text-[24px] font-semibold uppercase leading-none tracking-[0.02em] text-white">{who.name.split(" ")[0]}</b></span>
        </div>
        <div className="absolute flex items-center overflow-hidden rounded-b-[14px] rounded-tr-[14px] bg-[#131a26] pl-[16px] pr-4" style={{ left: x, top: y + h - 32, height: 34, minWidth: w, maxWidth: tw - 122 }}>
          <span className="truncate leading-none" style={lineStyle}>{line}</span>
          {bar}
        </div>
        <span className="absolute" style={{ right: DESIGN_W - tx - tw + 10, top: ty + th - 51 }}>{!plain && <State tall word={said} colour={tone} talking={talking} />}</span>
      </div>
    );
  }
  return (
    <div aria-hidden data-testid={`plate-${who.key}`} className="pointer-events-none absolute flex items-center gap-4 overflow-hidden rounded-[22px] border-[1.5px] bg-[#04101f] pl-[17px] pr-4"
      style={{ left: x - 1, top: y - 1, height: h + 3, minWidth: w + 3, maxWidth: Math.min(400, edge - x - 12), borderColor: talking ? "#3dffb0" : "rgba(80,150,190,0.65)", boxShadow: talking ? "0 0 22px rgba(61,255,176,0.6)" : "0 0 14px rgba(0,30,60,0.8)" }}>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-[12px]"><Dot colour={dot} /><b className="truncate font-display text-[25px] font-semibold leading-[1.1] text-white">{who.name.split(" ")[0]}</b><span className="ml-auto pl-1">{!plain && <State word={said} colour={tone} talking={talking} />}</span></span>
        <span className="block truncate pl-[23px] leading-[1.25]" style={lineStyle}>{line}</span>
      </span>
      {bar}
    </div>
  );
}

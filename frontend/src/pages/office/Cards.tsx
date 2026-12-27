import { statusWord } from "../../lib/office";
import type { Pose } from "../../lib/office";
import { Glyph } from "./Glyph";
import { CABIN_NO, at } from "./seats";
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

/** Two small lights: speaking or being talked to, and at work. */
function Lights({ talking, busy, round = false }: { talking: boolean; busy: boolean; round?: boolean }) {
  const one = (name: "mic" | "camera", on: boolean, title: string) => (
    <span title={title} className={round ? "grid h-[40px] w-[40px] place-items-center rounded-full border border-white/20 bg-[#101722]" : ""} style={{ color: on ? "#3dffb0" : round ? "#fff" : "#9fb9cc", filter: on ? "drop-shadow(0 0 5px #20D98A)" : undefined }}>
      <Glyph name={name} size={round ? 23 : 22} />
    </span>
  );
  return <>{one("mic", talking, talking ? "Talking" : "Quiet")}{one("camera", busy, busy ? "At work" : "Free")}</>;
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
  const busy = who.pose === "working" || who.pose === "thinking" || who.pose === "reviewing";
  const dot = who.pose === "idle" || who.pose === "completed" ? "#2ee56b" : colour;
  const line = who.task ? `${word.charAt(0)}${word.slice(1).toLowerCase()}: ${who.task}` : short(who.title);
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
          {!who.task && <span className="shrink-0 whitespace-pre leading-none" style={lineStyle}>{`  •  Glass Cabin 0${CABIN_NO[who.key]}`}</span>}
          {bar}
        </div>
        <span className="absolute flex gap-[8px]" style={{ left: tx + tw - 101, top: ty + th - 51 }}><Lights round talking={talking} busy={busy} /></span>
        {(talking || state) && (
          <span className="absolute flex items-center gap-2 rounded-[14px] bg-[#131a26]/90 px-3 text-[17px] text-white" style={{ left: tx + 11, top: ty + 9, height: 32 }}>
            {talking && <span className="flex h-[16px] items-end gap-[3px]">{[9, 16, 12, 7].map((v, i) => <i key={i} className="office-wave w-[3px] rounded-full" style={{ height: v, background: office.accent, animationDelay: `${-i * 0.23}s` }} />)}</span>}
            {talking ? "Speaking" : state}
          </span>
        )}
      </div>
    );
  }
  return (
    <div aria-hidden data-testid={`plate-${who.key}`} className="pointer-events-none absolute flex items-center gap-4 overflow-hidden rounded-[22px] border-[1.5px] bg-[#04101f] pl-[17px] pr-4"
      style={{ left: x - 1, top: y - 1, height: h + 3, minWidth: w + 3, maxWidth: Math.min(362, edge - x - 12), borderColor: talking ? "#3dffb0" : "rgba(80,150,190,0.65)", boxShadow: talking ? "0 0 22px rgba(61,255,176,0.6)" : "0 0 14px rgba(0,30,60,0.8)" }}>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-[12px]"><Dot colour={dot} /><b className="truncate font-display text-[25px] font-semibold leading-[1.1] text-white">{who.name.split(" ")[0]}</b>{state && <span className="text-[15px]" style={{ color: office.accent }}>{state}</span>}</span>
        <span className="block truncate pl-[23px] leading-[1.25]" style={lineStyle}>{line}</span>
      </span>
      <span className="flex shrink-0 gap-[10px]"><Lights talking={talking} busy={busy} /></span>
      {bar}
    </div>
  );
}

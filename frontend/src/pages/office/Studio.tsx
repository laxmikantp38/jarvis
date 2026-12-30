import type { CSSProperties, ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { useCoreState } from "../../lib/core";
import type { GrowthDoc } from "../../lib/growth";
import { statusWord } from "../../lib/office";
import { useResource } from "../../lib/resource";
import { useSpaces } from "../../lib/spaces";
import type { Overview } from "../../lib/types";
import { Logo, Wave, lettered } from "./Cards";
import type { Seated } from "./Cards";
import { inRupees, missionsOf, rupees } from "./missions";
import type { Mission } from "./missions";
import { OWNER, at } from "./seats";
import type { OfficeSpec, Rect } from "./seats";

/**
 * What is written in the Windows room (scripts/office_windows.py takes the painted words out): the company's name,
 * the three boards on the wall, the desks, the name plates. Everything here is live; nothing is made up.
 */
const TONE = { done: "#22c55e", open: "#38bdf8", working: "#60a5fa", attention: "#ffb547" };
const BRANDS: { key: string; name: string; r: Rect }[] = [
  { key: "ghumr", name: "GHUMR", r: [1872, 186, 170, 166] }, { key: "bazaar", name: "Bazaar", r: [1872, 338, 170, 122] }, { key: "railzy", name: "Railzy", r: [1872, 466, 170, 114] },
];
/** Things that carry the company's mark: the place, the mark's height, and how the thing is turned. */
const PRINTED: { r: Rect; mark: number; turn?: string }[] = [
  { r: [210, 646, 50, 40], mark: 20, turn: "skewY(-3deg)" }, { r: [377, 641, 50, 40], mark: 20, turn: "skewY(-3deg)" }, { r: [532, 633, 50, 40], mark: 20, turn: "skewY(-3deg)" },
  { r: [681, 625, 50, 40], mark: 19, turn: "skewY(-3deg)" }, { r: [818, 617, 46, 40], mark: 18, turn: "skewY(-3deg)" },
  { r: [1196, 834, 56, 46], mark: 26 }, { r: [1352, 792, 104, 78], mark: 46, turn: "rotate(1.5deg)" },
];

function Sign({ company, r, size }: { company: Overview["company"]; r: Rect; size: number }) {
  if (!company?.name) return null;
  return (
    <div aria-hidden className="pointer-events-none absolute flex items-center justify-center gap-[22px]" style={at(r)}>
      <Logo logo={company.logo} system="windows" height={size * 1.75} />
      <span className="text-white">
        <b className="block whitespace-nowrap font-display font-semibold leading-none" style={{ fontSize: size, letterSpacing: "0.05em", textShadow: "0 2px 8px rgba(0,0,0,0.7)" }}>{lettered(company.name)}</b>
        <span className="block whitespace-nowrap uppercase leading-none text-[#29b6e8]" style={{ fontSize: size * 0.42, marginTop: size * 0.2, letterSpacing: "0.12em" }}>{company.tagline}</span>
      </span>
    </div>
  );
}

export function Printed({ company, r, mark, turn }: { company: Overview["company"]; r: Rect; mark: number; turn?: string }) {
  if (!company?.name) return null;
  return (
    <span aria-hidden className="pointer-events-none absolute flex flex-col items-center justify-center" style={{ ...at(r), transform: turn, gap: mark * 0.1 }}>
      <Logo logo={company.logo} system="windows" height={mark} />
      <b className="whitespace-nowrap font-display font-bold leading-none text-white/90" style={{ fontSize: mark * 0.42, letterSpacing: "0.05em" }}>{lettered(company.name)}</b>
    </span>
  );
}

function Tick({ tone }: { tone: Mission["tone"] }) {
  const c = TONE[tone];
  return (
    <span aria-hidden className={`grid h-[26px] w-[26px] shrink-0 place-items-center rounded-full border-[2.5px] ${tone === "working" ? "talk-turn" : ""}`} style={{ borderColor: c, borderTopColor: tone === "working" ? "transparent" : c, background: tone === "done" ? c : "transparent" }}>
      {tone === "done" && <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="4" strokeLinecap="round"><path d="M4 13l5 5L20 6" /></svg>}
      {tone === "open" && <i className="h-2 w-2 rounded-full" style={{ background: c }} />}
      {tone === "attention" && <b className="text-[15px] leading-none" style={{ color: c }}>!</b>}
    </span>
  );
}

function Board({ r, title, note, children }: { r: Rect; title: string; note?: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="absolute flex flex-col text-white" style={at(r)}>
      <h3 className="mb-[6px] flex items-baseline justify-between font-display text-[22px] font-semibold leading-tight">{title}{note && <span className="text-[13px] font-normal text-[#8fb4cc]">{note}</span>}</h3>
      {children}
    </section>
  );
}

function MissionHub({ data }: { data: Overview }) {
  const go = useNavigate();
  return (
    <Board r={[832, 284, 200, 186]} title="Mission Hub">
      {missionsOf(useSpaces(data, null), data).map((m) => (
        <button key={m.label} type="button" data-tone={m.tone} onClick={() => go(m.key ? `/w/${m.key}` : "/approvals")} className="flex items-center gap-[10px] border-t border-[#2a5a80]/50 py-[4px] text-left hover:bg-white/5">
          <Tick tone={m.tone} />
          <span className="min-w-0"><b className="block truncate text-[16px] font-medium leading-[1.1]">{m.label}</b><span className="block truncate text-[12.5px] leading-[1.15]" style={{ color: TONE[m.tone] }}>{m.note}</span></span>
        </button>
      ))}
    </Board>
  );
}

const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

/** The shop's last weekly report, and the days' revenue as bars. */
function Business() {
  const go = useNavigate();
  const { data } = useResource<GrowthDoc>("/api/growth", null, 300_000);
  const week = data?.weekly?.available === false ? null : data?.weekly;
  const m = week?.metrics ?? {};
  const days = (data?.days ?? []).map((d) => ({ day: d.day, n: rupees(d.revenue) ?? 0 }));
  const most = Math.max(1, ...days.map((d) => d.n));
  const rows = [
    ["Revenue", inRupees(rupees(m.revenue))], ["Orders", m["orders.counted"] ?? "–"],
    ["Conversion", week?.web?.conversion?.pct ?? "–"], ["Marketing", inRupees(rupees(data?.budget?.spent))],
  ];
  return (
    <button type="button" aria-label="Business overview: open the growth report" onClick={() => go("/reports?tab=growth")} className="absolute text-left hover:brightness-125" style={at([1398, 278, 226, 194])}>
      <Board r={[0, 0, 226, 194]} title="Business Overview">
        <span aria-hidden className="relative mb-[4px] flex h-[42px] items-end gap-[4px] border-b border-[#2a5a80]/70" title="Revenue, day by day">
          <em className="absolute left-0 top-0 text-[12px] not-italic leading-none text-[#8fb4cc]">{week ? `${day(week.period.from)} – ${day(week.period.to)}` : "No report yet"}</em>
          {days.map((d) => <i key={d.day} title={`${day(d.day)}: ${inRupees(d.n)}`} className="flex-1 bg-gradient-to-t from-[#0e7fb8] to-[#2fc4f0]" style={{ height: `${Math.max(6, (d.n / most) * 100)}%`, opacity: d.n ? 1 : 0.45 }} />)}
        </span>
        {rows.map(([label, value]) => <span key={label} className="flex justify-between border-b border-[#2a5a80]/40 text-[15px] leading-[23px]"><span>{label}</span><b className="font-medium">{value}</b></span>)}
      </Board>
    </button>
  );
}

export function Studio({ data, office, onAssistant, onMeeting }: { data: Overview; office: OfficeSpec; onAssistant: () => void; onMeeting: () => void }) {
  const go = useNavigate();
  const core = useCoreState();
  const known = new Set(useSpaces(data, null).map((s) => s.key));
  return (
    <>
      <div data-testid="company-sign"><Sign company={data.company} r={office.sign} size={46} /></div>
      <Sign company={data.company} r={[1062, 1006, 470, 86]} size={46} />
      {PRINTED.map((p) => <Printed key={p.r[0]} company={data.company} {...p} />)}
      <MissionHub data={data} />
      <button type="button" data-testid="hologram" aria-label={`Message ${data.name}`} title={`Message ${data.name}`} onClick={onAssistant} className="absolute hover:brightness-125" style={at([1064, 270, 302, 208])}>
        <span aria-hidden data-core={core} className="fx-pulse absolute rounded-full" style={{ left: 86, top: 0, width: 130, height: 136, "--pulse-s": core === "idle" ? "5s" : "1.6s", background: "radial-gradient(closest-side, rgba(40,160,255,0.35), transparent)" } as CSSProperties} />
        <b className="absolute inset-x-0 bottom-[34px] text-center font-display text-[36px] font-bold leading-none tracking-wide text-white" style={{ textShadow: "0 0 14px #0a7cff" }}>{data.name.toUpperCase()}</b>
        <span className="absolute inset-x-0 bottom-[13px] text-center text-[17px] leading-none tracking-wide text-white">AI COMMANDER</span>
      </button>
      <Business />
      <div aria-hidden className="pointer-events-none absolute flex flex-col items-center text-white" style={{ ...at([692, 696, 112, 126]), transform: "skewY(-4deg)" }}>
        <svg width="42" height="42" viewBox="0 0 24 24" fill="none" stroke="#2fb9f0" strokeWidth="1.8" strokeLinejoin="round"><path d="M4 4h16v12h-9l-5 4v-4H4z" /><path d="M8 8.5h8M8 11.7h5" strokeLinecap="round" /></svg>
        <b className="mt-[7px] text-[21px] font-semibold leading-none">Social</b>
        <span className="mt-[7px] text-center text-[15.5px] leading-[1.2]">Posts &amp;<br />Content</span>
      </div>
      <button type="button" aria-label="Meeting room" title="Call the team together" onClick={onMeeting} className="office-seat absolute rounded-[10px]" style={at([152, 252, 164, 168])} />
      {BRANDS.filter((b) => known.has(b.key)).map((b) => <button key={b.key} type="button" aria-label={`Open ${b.name}`} title={`Open ${b.name}`} onClick={() => go(`/w/${b.key}`)} className="office-seat absolute rounded-[16px]" style={at(b.r)} />)}
    </>
  );
}

/** Short enough for a card above somebody's head. */
const ROLE: Record<string, string> = { growth: "Growth (CGO)", manager: "Social & Content" };

const GOLD: CSSProperties = { background: "linear-gradient(#fff3d6, #e2b878)", WebkitBackgroundClip: "text", backgroundClip: "text", color: "transparent" };

/** Over the people: a small card above each at the long desk, and the two plates in front. */
export function Plates({ people, speaks, office, inMeeting }: { people: Seated[]; speaks: (key: string) => boolean; office: OfficeSpec; inMeeting: string[] }) {
  return people.map((who) => {
    const { word, colour } = statusWord(who.key, who.pose);
    const talking = speaks(who.key);
    const tone = talking ? "#3dffb0" : inMeeting.includes(who.key) ? office.accent : who.pose === "idle" ? "#2ee56b" : colour;
    const said = talking ? "Speaking" : inMeeting.includes(who.key) ? "In meeting" : `${word.charAt(0)}${word.slice(1).toLowerCase()}`;
    const title = ROLE[who.key] ?? /\(([A-Z]{2,5})\)/.exec(who.title)?.[1] ?? who.title.split(" / ")[0];
    const name = who.name.split(" ")[0];
    const dot = <i className="h-[9px] w-[9px] shrink-0 rounded-full" style={{ background: tone, boxShadow: `0 0 7px ${tone}` }} />;
    const state = <span className="ml-auto shrink-0 text-[12.5px] font-semibold leading-none" style={{ color: tone }}>{said}</span>;
    const front = who.key === OWNER || who.key === "assistant";
    if (front) {
      const quiet = who.pose === "idle" && !talking && !inMeeting.includes(who.key);
      return (
        <div key={who.key} aria-hidden data-testid={`plate-${who.key}`} className="pointer-events-none absolute flex flex-col items-center justify-center px-3 text-center" style={at(office.plate[who.key])}>
          <b className="font-display text-[27px] font-bold uppercase leading-none tracking-[0.03em]" style={GOLD}>{name}</b>
          <span className="mt-[6px] max-w-full truncate text-[18px] leading-none text-[#fbeedd]">{who.task || title}</span>
          {talking && <span aria-hidden className="absolute -inset-[7px] rounded-[10px] fx-pulse" style={{ "--pulse-s": "1.4s", boxShadow: `0 0 26px 6px ${tone}`, border: `2px solid ${tone}` } as CSSProperties} />}
          {talking && <span className="absolute -top-[54px] flex items-center gap-[10px] whitespace-nowrap rounded-full border-2 bg-[#06140f]/95 px-[18px] py-[9px] text-[19px] font-semibold leading-none" style={{ borderColor: tone, color: tone, boxShadow: `0 0 22px ${tone}` }}><Wave colour={tone} />{who.key === OWNER ? "You are speaking" : `${name} is speaking`}</span>}
          {!quiet && !talking && <span className="absolute -top-[30px] flex items-center gap-[6px] rounded-full border bg-[#0a0d14]/90 px-3 py-[6px]" style={{ borderColor: tone }}>{dot}{state}</span>}
        </div>
      );
    }
    return (
      <div key={who.key} aria-hidden data-testid={`plate-${who.key}`} className="pointer-events-none absolute flex flex-col justify-center overflow-hidden rounded-[11px] border bg-[#04101f]/90 px-[9px]" style={{ ...at(office.plate[who.key]), borderColor: talking ? tone : "rgba(80,170,215,0.6)", boxShadow: talking ? `0 0 18px ${tone}` : "0 2px 10px rgba(0,0,0,0.6)" }}>
        <span className="flex items-center gap-[6px]">{dot}<b className="truncate font-display text-[16px] font-semibold leading-[1.15] text-white">{name}</b>{state}</span>
        <span className="block truncate text-[12.5px] leading-[1.25]" style={{ color: who.task ? "#8ff0d0" : "#b9d3e6" }}>{who.task || title}</span>
        {who.progress !== null && <span className="absolute bottom-0 left-0 h-[3px]" style={{ width: `${who.progress}%`, background: office.accent }} />}
      </div>
    );
  });
}

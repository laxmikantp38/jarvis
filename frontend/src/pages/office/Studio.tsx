import type { CSSProperties, ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useCoreState } from "../../lib/core";
import type { GrowthDoc } from "../../lib/growth";
import { statusWord } from "../../lib/office";
import { useResource } from "../../lib/resource";
import { useSpaces } from "../../lib/spaces";
import type { Overview } from "../../lib/types";
import { Logo, Wave } from "./Cards";
import type { Seated } from "./Cards";
import { inRupees, missionsOf, rupees } from "./missions";
import type { Mission } from "./missions";
import { OWNER, at } from "./seats";
import type { OfficeSpec, Rect } from "./seats";
import { warped } from "./warp";
import type { Corners } from "./warp";

/**
 * What is written in the Windows room (scripts/office_windows.py takes the painted words out): the company's name,
 * the menu and the two boards on the wall, the laptops, the name plates. Everything here is live; nothing is made up.
 */
const TONE = { done: "#22c55e", open: "#38bdf8", working: "#60a5fa", attention: "#ffb547" };
const BRANDS: { key: string; name: string; r: Rect }[] = [
  { key: "ghumr", name: "GHUMR", r: [1786, 246, 210, 80] }, { key: "bazaar", name: "Bazaar", r: [1787, 327, 209, 76] }, { key: "railzy", name: "Railzy", r: [1788, 407, 209, 73] },
];
/** Things that carry the company's mark: the place, and the mark's height. */
const PRINTED: { r: Rect; mark: number }[] = [
  ...[296, 527, 716, 1527, 1747].map((x) => ({ r: [x, 688, 76, 54] as Rect, mark: 27 })),
  { r: [1096, 832, 140, 110], mark: 62 }, { r: [146, 886, 80, 60], mark: 28 },
];
const NAMED: CSSProperties = { textShadow: "0 0 9px #2f7dff, 0 0 2px #9cc6ff" };

/** The three boards hang at an angle: their corners in the room, and the size they are written at. */
const WALL: Record<"menu" | "missions" | "business", { corners: Corners; size: [number, number] }> = {
  menu: { corners: [[74, 142], [314, 184], [314, 612], [74, 642]], size: [240, 478] },
  missions: { corners: [[424, 262], [716, 276], [716, 432], [424, 438]], size: [292, 168] },
  business: { corners: [[1420, 266], [1708, 260], [1708, 494], [1420, 494]], size: [288, 230] },
};

function Hung({ on, children }: { on: keyof typeof WALL; children: ReactNode }) {
  const { corners, size: [w, h] } = WALL[on];
  return <div className="absolute left-0 top-0 origin-top-left" style={{ width: w, height: h, transform: warped(w, h, corners) }}>{children}</div>;
}

function Printed({ company, r, mark }: { company: Overview["company"]; r: Rect; mark: number }) {
  if (!company?.name) return null;
  return (
    <span aria-hidden className="pointer-events-none absolute flex flex-col items-center justify-center" style={{ ...at(r), gap: mark * 0.14, filter: "drop-shadow(0 0 7px rgba(40,120,255,0.8))" }}>
      <Logo logo={company.logo} system="windows" height={mark} />
      <b className="whitespace-nowrap font-display font-bold leading-none text-white" style={{ ...NAMED, fontSize: mark * 0.45, letterSpacing: "0.02em" }}>{company.name.toUpperCase()}</b>
    </span>
  );
}

/** The menu on the left wall: the pages used most, with what is really waiting on each. */
function Menu({ data, spaces }: { data: Overview; spaces: number }) {
  const rows: [text: string, to: string, icon: string, count?: number][] = [
    ["Overview", "/", ICON.home], ["Projects", "/projects", ICON.clip, spaces], ["Tasks", "/tasks", ICON.clip, data.kpis.active], ["Marketing", "/social", ICON.horn], ["Content", "/content", ICON.clip],
    ["Analytics", "/reports", ICON.bars], [`Team (${data.team.length})`, "/team", ICON.people], ["Automation", "/automations", ICON.gear], ["Integrations", "/settings?tab=integrations", ICON.link],
  ];
  return (
    <Hung on="menu">
      <nav aria-label="On the wall" className="flex h-full flex-col text-white">
        <div data-testid="company-sign" className="mb-[14px] flex h-[62px] items-center gap-[12px] pl-[6px]">
          <Logo logo={data.company?.logo} system="windows" height={56} />
          <span className="min-w-0"><b className="block truncate font-display text-[31px] font-bold leading-none">{(data.company?.name || data.name).toUpperCase()}</b><span className="mt-[5px] block text-[16px] leading-none">Command Center</span></span>
        </div>
        {rows.map(([text, to, icon, count], i) => (
          <Link key={text} to={to} aria-current={i === 0 ? "page" : undefined} className={`flex h-[42px] shrink-0 items-center gap-[16px] rounded-[9px] pl-[12px] pr-[14px] text-[18.5px] ${i === 0 ? "border border-[#4db8ff] bg-gradient-to-r from-[#1c7dff]/70 to-[#0b3f94]/70" : "border-b border-[#2a6fb0]/25 hover:bg-[#1c7dff]/25"}`}>
            <svg aria-hidden width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" className="shrink-0"><path d={icon} /></svg>
            <span className="truncate">{text}</span>{count !== undefined && <b className="ml-auto font-medium">{count}</b>}
          </Link>
        ))}
      </nav>
    </Hung>
  );
}
const ICON = {
  home: "M3 12l9-8 9 8M6 10v10h4v-6h4v6h4V10", clip: "M5 5h14v16H5zM9 3h6v4H9zM9 14l2 2 4-4", horn: "M4 10v4h4l9 5V5l-9 5zM8 14l2 6M20 9.500v5", bars: "M4 21v-6h3v6zM10.500 21V10h3v11zM17 21V4h3v17z",
  people: "M9 11a3.500 3.500 0 100-7 3.500 3.500 0 000 7zM2.500 20c0-4 3-6 6.500-6s6.500 2 6.500 6M16 4.500a3.500 3.500 0 010 6.500M18 14.500c2.300.8 3.500 2.700 3.500 5.500",
  gear: "M12 15.500a3.500 3.500 0 100-7 3.500 3.500 0 000 7zM12 2.500v3M12 18.500v3M2.500 12h3M18.500 12h3M5.300 5.300l2.100 2.100M16.600 16.600l2.100 2.100M5.300 18.700l2.100-2.100M16.600 7.400l2.100-2.100",
  link: "M8.500 15.500a4 4 0 110-7c3 0 4 7 7 7a4 4 0 100-7c-3 0-4 7-7 7z", target: "M11 4a9 9 0 109 9M11 8.500a4.500 4.500 0 104.500 4.500M11 13l9-9M17 4v3h3",
};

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

function Title({ icon, children, note }: { icon: string; children: ReactNode; note?: string }) {
  return (
    <h3 className="mb-[6px] flex h-[34px] shrink-0 items-center gap-[12px] font-display text-[23px] font-semibold leading-none text-white">
      <svg aria-hidden width="29" height="29" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.700" strokeLinecap="round" strokeLinejoin="round"><path d={icon} /></svg>
      {children}{note && <span className="ml-auto text-[12.5px] font-normal text-[#8fc4ec]">{note}</span>}
    </h3>
  );
}

function MissionHub({ data }: { data: Overview }) {
  const go = useNavigate();
  return (
    <Hung on="missions">
      <section aria-label="Mission Hub" className="flex h-full flex-col text-white">
        <Title icon={ICON.target}>Mission Hub</Title>
        {missionsOf(useSpaces(data, null), data).map((m) => (
          <button key={m.label} type="button" data-tone={m.tone} onClick={() => go(m.key ? `/w/${m.key}` : "/approvals")} className="flex h-[31px] shrink-0 items-center gap-[11px] rounded-md text-left hover:bg-[#1c7dff]/25">
            <Tick tone={m.tone} />
            <b className="min-w-0 truncate text-[17px] font-medium">{m.label}</b>
            <span className="ml-auto shrink-0 rounded-[6px] px-[8px] py-[4px] text-[12.5px] font-medium leading-none" style={{ color: TONE[m.tone], background: `${TONE[m.tone]}2e` }}>{m.note}</span>
          </button>
        ))}
      </section>
    </Hung>
  );
}

const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

/** The shop's last weekly report, and the days' revenue as bars. */
function Business() {
  const go = useNavigate();
  const { data, loading } = useResource<GrowthDoc>("/api/growth", null, 300_000);
  const week = data?.weekly?.available === false ? null : data?.weekly;
  const m = week?.metrics ?? {};
  const days = (data?.days ?? []).map((d) => ({ day: d.day, n: rupees(d.revenue) ?? 0 }));
  const most = Math.max(1, ...days.map((d) => d.n));
  const rows = [
    ["Revenue", inRupees(rupees(m.revenue))], ["Orders", m["orders.counted"] ?? "–"],
    ["Conversion", week?.web?.conversion?.pct ?? "–"], ["Marketing", inRupees(rupees(data?.budget?.spent))],
  ];
  return (
    <Hung on="business">
      <button type="button" aria-label="Business overview: open the growth report" onClick={() => go("/reports?tab=growth")} className="flex h-full w-full flex-col text-left text-white hover:brightness-125">
        <Title icon={ICON.bars}>Business Overview</Title>
        {rows.map(([label, value]) => <span key={label} className="flex h-[29px] shrink-0 items-center justify-between text-[17.5px]"><span>{label}</span><b className="font-medium">{value}</b></span>)}
        <span aria-hidden className="mt-[8px] text-[12.5px] leading-none text-[#8fc4ec]">{week ? `${day(week.period.from)} – ${day(week.period.to)}` : loading ? "Reading..." : "No report yet"}</span>
        <span aria-hidden className="relative mt-[4px] flex min-h-0 flex-1 items-end gap-[4px]" title="Revenue, day by day">
          {days.map((d) => <i key={d.day} title={`${day(d.day)}: ${inRupees(d.n)}`} className="flex-1 bg-gradient-to-t from-[#0e7fd8] to-[#54d0ff]" style={{ height: `${Math.max(8, (d.n / most) * 100)}%`, opacity: d.n ? 1 : 0.45 }} />)}
        </span>
      </button>
    </Hung>
  );
}

export function Studio({ data, onAssistant }: { data: Overview; onAssistant: () => void }) {
  const go = useNavigate();
  const core = useCoreState();
  const spaces = useSpaces(data, null);
  const known = new Set(spaces.map((s) => s.key));
  return (
    <>
      {PRINTED.map((p) => <Printed key={p.r[0]} company={data.company} {...p} />)}
      <Menu data={data} spaces={spaces.length} />
      <MissionHub data={data} />
      <button type="button" data-testid="hologram" aria-label={`Message ${data.name}`} title={`Message ${data.name}`} onClick={onAssistant} className="absolute hover:brightness-125" style={at([806, 92, 572, 428])}>
        <span aria-hidden data-core={core} className="fx-pulse absolute rounded-full" style={{ left: 141, top: 20, width: 300, height: 300, "--pulse-s": core === "idle" ? "5s" : "1.6s", background: "radial-gradient(closest-side, rgba(40,160,255,0.3), transparent)" } as CSSProperties} />
        <b className="absolute inset-x-0 top-[342px] text-center font-display text-[50px] font-bold leading-none tracking-wide text-white" style={{ textShadow: "0 0 18px #0a7cff, 0 0 5px #0a7cff" }}>{data.name.toUpperCase()}</b>
        <span className="absolute inset-x-0 top-[394px] text-center text-[21px] leading-none tracking-[0.06em] text-white" style={{ textShadow: "0 0 8px #0a4cc0" }}>AI COMMANDER</span>
      </button>
      <Business />
      {BRANDS.filter((b) => known.has(b.key)).map((b) => <button key={b.key} type="button" aria-label={`Open ${b.name}`} title={`Open ${b.name}`} onClick={() => go(`/w/${b.key}`)} className="office-seat absolute rounded-[14px]" style={at(b.r)} />)}
    </>
  );
}

/** Short enough for a card above somebody's head. */
const ROLE: Record<string, string> = { growth: "Growth (CGO)", manager: "Social & Content" };

const GOLD: CSSProperties = { background: "linear-gradient(#fff3d6, #e2b878)", WebkitBackgroundClip: "text", backgroundClip: "text", color: "transparent" };

/** The name plates on the desks: the name in gold, and under it the title, or the job while there is one. */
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
    const busy = talking || who.pose !== "idle" || inMeeting.includes(who.key);
    return (
      <div key={who.key} aria-hidden data-testid={`plate-${who.key}`} className="pointer-events-none absolute flex flex-col items-center justify-center text-center" style={at(office.plate[who.key])}>
        <span className="flex max-w-full items-center gap-[6px]">{dot}<b className="truncate font-display text-[20px] font-bold uppercase leading-none tracking-[0.02em]" style={GOLD}>{name}</b></span>
        <span className="mt-[5px] max-w-full truncate text-[14px] leading-[1.15]" style={{ color: who.task ? "#8ff0d0" : "#f3f6fb" }}>{who.task || title}</span>
        {talking && <span aria-hidden className="absolute -inset-[7px] rounded-[9px] fx-pulse" style={{ "--pulse-s": "1.4s", boxShadow: `0 0 20px 5px ${tone}`, border: `2px solid ${tone}` } as CSSProperties} />}
        {busy && <span className="absolute left-1/2 top-[56px] -translate-x-1/2 rounded-full border bg-[#04101f]/90 px-[10px] py-[4px]" style={{ borderColor: tone }}>{state}</span>}
        {who.progress !== null && <span className="absolute -bottom-[4px] left-0 h-[3px] rounded-full" style={{ width: `${who.progress}%`, background: office.accent }} />}
      </div>
    );
  });
}

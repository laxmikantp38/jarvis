import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { useChrome } from "../../app/chrome";
import { useNow } from "../../lib/clock";
import type { Overview } from "../../lib/types";
import { Logo, lettered } from "./Cards";
import { Glyph } from "./Glyph";
import type { GlyphName } from "./Glyph";
import type { OfficeSpec, System } from "./seats";

export interface HeaderProps {
  office: OfficeSpec;
  system: System;
  data: Overview;
  online: number;
  micOff: boolean;
  onMic: () => void;
  onCamera: () => void;
  meeting: boolean;
  onMeeting: () => void;
  onLounge: () => void;
  onRestart: () => void;
  /** The page's name beside the assistant's, as the design's "TEAM SCREEN". */
  page?: string;
  /** Only in the office are its views (Mac) switched here; elsewhere they lead to it. */
  inOffice?: boolean;
  /** Where the message bar is always there, the button goes to it. */
  onChat?: () => void;
}

const ICON = "grid h-[46px] w-[46px] shrink-0 place-items-center rounded-xl text-white/85 hover:bg-white/10 hover:text-white";

function Act({ name, label, onClick, on = false, dot = false }: { name: GlyphName; label: string; onClick: () => void; on?: boolean; dot?: boolean }) {
  return (
    <button type="button" className={`${ICON} relative`} aria-label={label} title={label} aria-pressed={on} onClick={onClick} style={on ? { color: "var(--accent)" } : undefined}>
      <Glyph name={name} size={31} />{dot && <i className="absolute right-[7px] top-[7px] h-[11px] w-[11px] rounded-full bg-[#ff5a3c]" />}
    </button>
  );
}

function Go({ to, name, label, dot = false }: { to: string; name: GlyphName; label: string; dot?: boolean }) {
  return <Link to={to} className={`${ICON} relative`} aria-label={label} title={label}><Glyph name={name} size={31} />{dot && <i className="absolute right-[7px] top-[7px] h-[11px] w-[11px] rounded-full bg-[#ff5a3c]" />}</Link>;
}

/** The mark and the company's name; a click opens all pages. */
function Brand({ data, system, office, size }: { data: Overview; system: System; office: OfficeSpec; size: number }) {
  const { openMenu, menuOpen } = useChrome();
  const company = data.company;
  return (
    <button type="button" onClick={openMenu} aria-label="Open menu" aria-expanded={menuOpen} aria-controls="sections" title="All pages" className="flex shrink-0 items-center gap-[14px] rounded-xl px-1 text-left text-white hover:bg-white/5">
      <Glyph name="menu" size={30} />
      <Logo logo={company?.logo} system={system} height={size * 1.55} />
      <span>
        <b className="block font-display font-semibold leading-none" style={{ fontSize: size, letterSpacing: "0.06em" }}>{lettered(company?.name || data.name)}</b>
        <span className="mt-[7px] block uppercase leading-none" style={{ fontSize: size * 0.48, letterSpacing: system === "mac" ? "0.22em" : "0.06em", color: office.accent }}>{company?.tagline}</span>
      </span>
    </button>
  );
}

function Clock({ data }: { data: Overview }) {
  const now = new Date(useNow(data.now));
  const day = now.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: data.zone });
  const time = now.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", timeZone: data.zone });
  return <span className="flex items-center gap-3 whitespace-nowrap text-[18px]"><Glyph name="calendar" size={27} />{day}<span className="pl-1">{time}</span></span>;
}

export function Header(p: HeaderProps) {
  const { chat, setChat, waiting } = useChrome();
  const { page = "Team Screen", inOffice = true } = p;
  const name = p.data.name.toUpperCase();
  const members = <>{p.online} {p.system === "mac" ? "Online" : "Members Online"}</>;
  const tools = (
    <>
      <Act name="camera" label="Camera" onClick={p.onCamera} />
      <Act name={p.micOff ? "micOff" : "mic"} label={p.micOff ? "Unmute the voice" : "Mute the voice"} onClick={p.onMic} />
    </>
  );
  const chatButton = <Act name="chat" label="Message the team" on={inOffice && chat} onClick={p.onChat ?? (() => setChat(!chat))} />;
  const again = <Act name="restart" label={`Restart ${p.data.name}`} onClick={p.onRestart} />;
  if (p.system === "windows") {
    return (
      <header data-testid="office-header" className="absolute inset-x-0 top-0 z-20 flex items-center border-b border-[#4d7f9f]/50 pl-[18px] pr-[26px]" style={{ height: p.office.header, background: "linear-gradient(180deg,#02071a,#040d24)" }}>
        <Brand data={p.data} system={p.system} office={p.office} size={33} />
        <span className="ml-[26px] h-[50px] w-px bg-white/25" />
        <div className="ml-[28px]">
          <p className="text-[19px] leading-none text-[#c9d6e4]">Windows Version</p>
          <h1 className="mt-[7px] flex items-center gap-4 font-display text-[26px] font-bold leading-none" style={{ color: p.office.accent }}>{name}<span className="max-w-[330px] truncate rounded-lg border px-2 py-[3px] text-[15px] font-semibold uppercase" style={{ borderColor: p.office.accent }}>{page}</span></h1>
        </div>
        <p className="absolute left-1/2 flex -translate-x-1/2 items-center gap-[12px] text-[20px]"><i className="h-[12px] w-[12px] rounded-full" style={{ background: p.data.online ? p.office.accent : "#ff5a3c", boxShadow: `0 0 10px ${p.office.accent}` }} />Team <span style={{ color: p.office.accent }}>•&nbsp; {members}</span></p>
        <div className="ml-auto flex items-center gap-[13px]">{tools}{chatButton}<Go to="/notifications" name="bell" label="Notifications" dot={waiting > 0} /><Go to="/settings" name="gear" label="Settings" />{again}</div>
      </header>
    );
  }
  const tab = (text: string, icon: ReactNode, on: boolean, act?: () => void, to?: string) => {
    const look = `flex h-[48px] items-center gap-3 rounded-full px-[24px] text-[19px] ${on ? "border text-white" : "text-[#d5dae3] hover:text-white"}`;
    const lit = on ? { borderColor: p.office.accent, background: "rgba(255,122,47,0.2)" } : undefined;
    return to ? <Link to={to} className={look}>{icon}{text}</Link> : <button type="button" className={look} style={lit} aria-pressed={on} onClick={act}>{icon}{text}</button>;
  };
  return (
    <header data-testid="office-header" className="absolute inset-x-0 top-0 z-20 text-white" style={{ height: p.office.header, background: "linear-gradient(180deg,#02050f,#040914)" }}>
      <div className="flex h-[56px] items-center pl-[24px] pr-[20px]">
        <p className="whitespace-nowrap text-[18px]">{[p.data.company?.name.toUpperCase(), p.data.company?.tagline].filter(Boolean).join(" ")} — Mac version</p>
        <h1 className="ml-[20px] rounded-[14px] border px-[12px] py-[5px] font-display text-[19px] font-medium leading-none tracking-[0.05em]" style={{ borderColor: p.office.accent, color: p.office.accent }}>{name} ⚡</h1>
        {!inOffice && <p className="ml-[14px] max-w-[330px] truncate text-[18px] font-semibold">{page}</p>}
        <div className="ml-auto flex items-center gap-[6px]">
          <p className="mr-3 flex items-center gap-[10px] text-[18px]"><i className="h-[12px] w-[12px] rounded-full bg-[#2ee56b]" />{members}</p>
          <Go to="/notifications" name="bell" label="Notifications" dot={p.data.kpis.approvals > 0 || waiting > 0} />
          <Clock data={p.data} />{tools}{chatButton}<Go to="/settings" name="gear" label="Settings" />{again}
          <img src="/assets/studio/design/owner.webp" alt="" className="h-[42px] w-[42px] rounded-full object-cover ring-2 ring-white/40" />
        </div>
      </div>
      <div className="relative flex h-[72px] items-center justify-center gap-[26px] pb-2">
        <Brand data={p.data} system={p.system} office={p.office} size={33} />
        <nav aria-label="Office views" className="flex items-center gap-1 rounded-full border border-white/15 bg-[#070d1a] p-px">
          {tab("Team", <Glyph name="person" size={25} />, inOffice && !p.meeting, undefined, inOffice ? undefined : "/office")}
          {tab("Glass Cabins", null, false, undefined, "/team")}
          {tab(p.meeting ? "End meeting" : "Meeting Room", null, p.meeting, p.onMeeting, inOffice ? undefined : "/office?open=meeting")}
          {tab("Common Lounge", null, false, p.onLounge, inOffice ? undefined : "/office?open=live")}
        </nav>
        <Link to="/" className="absolute right-[28px] flex h-[45px] items-center gap-3 rounded-full px-[20px] text-[19px] font-medium" style={{ background: p.office.accent }}><Glyph name="exit" size={24} />Leave</Link>
      </div>
    </header>
  );
}

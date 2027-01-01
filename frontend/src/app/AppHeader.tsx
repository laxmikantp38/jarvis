import type { CSSProperties } from "react";
import { Link, useLocation } from "react-router-dom";
import { Restarting, useRestart } from "../components/shutdown";
import { useNow } from "../lib/clock";
import { useLive } from "../lib/live";
import type { Overview } from "../lib/types";
import { Logo, lettered } from "../pages/office/Cards";
import { Glyph } from "../pages/office/Glyph";
import type { OfficeSpec, System } from "../pages/office/seats";
import { PageIcons } from "./PageIcons";
import { useChrome } from "./chrome";

/** The mark and the company's name; a click goes home. */
function Brand({ data, system, office, size }: { data: Overview; system: System; office: OfficeSpec; size: number }) {
  const company = data.company;
  const mac = system === "mac";
  return (
    <Link to="/" aria-label={`${company?.name || data.name}: home`} className="flex shrink-0 items-center gap-[12px] rounded-xl px-1 text-white hover:bg-white/5">
      <Logo logo={company?.logo} system={system} height={size * 1.55} />
      <span>
        <b className="block font-display font-semibold leading-none" style={{ fontSize: size, letterSpacing: "0.06em" }}>{mac ? lettered(company?.name || data.name) : (company?.name || data.name).toUpperCase()}</b>
        <span className="mt-[6px] block whitespace-nowrap uppercase leading-none" style={{ fontSize: size * 0.46, letterSpacing: mac ? "0.2em" : "0.06em", color: office.accent }}>{company?.tagline}</span>
      </span>
    </Link>
  );
}

function Clock({ data }: { data: Overview }) {
  const now = new Date(useNow(data.now));
  const day = now.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: data.zone });
  const time = now.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", timeZone: data.zone });
  return <span className="flex items-center gap-3 whitespace-nowrap text-[18px]"><Glyph name="calendar" size={25} />{day}<span className="pl-1">{time}</span></span>;
}

/** The office's own places, as the Mac's design has them. */
const PLACES: [text: string, to: string][] = [["Team", "/office"], ["Glass Cabins", "/team"], ["Meeting Room", "/office?open=meeting"], ["Common Lounge", "/office?open=live"]];

interface Props { office: OfficeSpec; system: System; scale: number; height: number; page: number }

/** The one header, fixed at the top of every page: the company, the assistant, and every page as an icon. */
export function AppHeader({ office, system, scale, height, page }: Props) {
  const { overview: data } = useLive();
  const { waiting } = useChrome();
  const { pathname } = useLocation();
  const again = useRestart(data?.name ?? "");
  const mac = system === "mac";
  const room = page / scale;
  const icons = <PageIcons office={mac} waiting={waiting} words={room >= (mac ? 1420 : 1900)} />;
  const online = data?.online ? data.team.filter((m) => office.plate[m.key]).length + 1 : 0;
  const title = <h1 className="font-display text-[25px] font-bold leading-none" style={{ color: office.accent }}>{data?.name.toUpperCase()}</h1>;
  const count = data && <p className="flex items-center gap-[8px] whitespace-nowrap text-[14px] leading-none text-white/85"><i className="h-[9px] w-[9px] rounded-full" style={{ background: data.online ? "#2ee56b" : "#ff5a3c" }} />{online} online</p>;
  const restart = data && (
    <button type="button" aria-label={`Restart ${data.name}`} title={`Restart ${data.name}`} onClick={() => void again.restart()} className="grid h-[46px] w-[46px] shrink-0 place-items-center rounded-xl text-white/85 hover:bg-white/10 hover:text-white">
      <Glyph name="restart" size={28} />
    </button>
  );
  return (
    <>
    <div data-testid="topbar" data-waiting={waiting} className="fixed inset-x-0 top-0 z-30 overflow-hidden" style={{ height, "--accent": office.accent } as CSSProperties}>
      <header className="absolute left-0 top-0 origin-top-left border-b text-white" style={{ width: room, height: office.header, transform: `scale(${scale})`, borderColor: `${office.accent}55`, background: mac ? "linear-gradient(180deg,#02050f,#040914)" : "linear-gradient(180deg,#02071a,#040d24)" }}>
        {mac ? (
          <>
            <div className="flex h-[62px] items-center gap-[18px] pl-[24px] pr-[18px]">
              {data && <Brand data={data} system={system} office={office} size={24} />}{title}{count}
              <nav aria-label="Office views" className="mx-auto flex items-center gap-1 rounded-full border border-white/15 bg-[#070d1a] p-px">
                {PLACES.map(([text, to]) => {
                  const on = pathname === to;
                  return <Link key={text} to={to} aria-current={on ? "page" : undefined} className={`flex h-[42px] items-center whitespace-nowrap rounded-full px-[22px] text-[17px] ${on ? "border text-white" : "text-[#d5dae3] hover:text-white"}`} style={on ? { borderColor: office.accent, background: "rgba(255,122,47,0.2)" } : undefined}>{text}</Link>;
                })}
              </nav>
              {data && <Clock data={data} />}{restart}
            </div>
            <div className="flex h-[68px] items-center justify-center px-[18px]">{icons}</div>
          </>
        ) : (
          <div className="flex h-full items-center gap-[18px] pl-[18px] pr-[14px]">
            {data && <Brand data={data} system={system} office={office} size={29} />}
            <span className="h-[50px] w-px shrink-0 bg-white/25" />
            <div className="shrink-0 space-y-[8px]">{title}{count}</div>
            <div className="flex min-w-0 flex-1 justify-center">{icons}</div>
            {restart}
          </div>
        )}
      </header>
    </div>
      {again.restarting && <Restarting name={data?.name ?? ""} />}
      {again.error && <p role="status" className="fixed right-4 z-40 mt-2 flex gap-3 rounded-xl border border-bad/60 bg-[#0b1a2e] px-4 py-2 text-sm" style={{ top: height }}>{again.error}<button type="button" aria-label="Dismiss" onClick={again.clearError}>×</button></p>}
    </>
  );
}

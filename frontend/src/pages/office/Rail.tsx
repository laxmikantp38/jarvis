import { ago } from "../../components/kit";
import { Person } from "../../components/Person";
import { Empty, describe } from "../../components/ui";
import { feedOf } from "../../lib/filter";
import { useLive } from "../../lib/live";
import { artOf, statusWord } from "../../lib/office";
import type { Overview } from "../../lib/types";
import type { OfficeMember } from "./data";
import { Panel } from "./Panel";

export type RailTab = "overview" | "feed";

function Pill({ m, meeting = false }: { m: OfficeMember; meeting?: boolean }) {
  const { word, colour } = meeting ? { word: "IN MEETING", colour: "#19d3ff" } : statusWord(m.key, m.pose);
  return (
    <span className="inline-flex shrink-0 items-center gap-[5px] rounded-full border px-[8px] py-[2px] text-[11.5px] font-semibold" style={{ borderColor: `${colour}99`, background: `${colour}26`, color: colour }}>
      <span aria-hidden className="grid h-[13px] w-[13px] place-items-center rounded-full border border-current text-[8px] leading-none">&#10003;</span>
      {word.charAt(0) + word.slice(1).toLowerCase()}
    </span>
  );
}

function Feed({ data }: { data: Overview }) {
  const { project } = useLive();
  const names = new Map(data.team.map((m) => [m.key, m.name]));
  const events = feedOf(data.events, project, 20);
  if (!events.length) return <Empty>Nothing has happened yet.</Empty>;
  return (
    <ul className="divide-y divide-white/10">
      {events.map((e) => (
        <li key={e.id} className="py-2 text-[13px]">
          <p className="line-clamp-2">{e.member && <b>{names.get(e.member) ?? e.member}: </b>}{describe(e.type, e.data)}</p>
          <p className="text-xs text-ink-dim">{ago(e.at)}</p>
        </li>
      ))}
    </ul>
  );
}

/** The design's "Live Operations" rail: the four employees, then the selected one's details, or the live event feed. */
export function Rail({ data, members, picked, onPick, live, tab, onTab, inMeeting = [] }: {
  data: Overview; members: OfficeMember[]; picked: OfficeMember | null; onPick: (key: string) => void;
  live: boolean; tab: RailTab; onTab: (t: RailTab) => void; inMeeting?: string[];
}) {
  return (
    <aside className="scroll flex h-full flex-col overflow-y-auto border-l-2 border-cyan/50 bg-[#061426]/95 px-[14px] pb-[12px] pt-[16px] tracking-[-0.02em]" aria-label="Live Operations">
      <header className="flex items-center justify-between px-[8px]">
        <h2 className="font-display text-[22px] font-bold leading-none">Live Operations</h2>
        <span className={`h-[13px] w-[13px] rounded-full ${live ? "fx-live bg-ok shadow-[0_0_12px_3px_rgba(32,217,138,0.7)]" : "bg-warn"}`} title={live ? "Live" : "Reconnecting"} />
      </header>
      <div role="tablist" aria-label="Live Operations views" className="mt-[14px] grid grid-cols-2 border-b border-cyan/25 pb-[12px]">
        {([["overview", "Overview"], ["feed", "Activity Feed"]] as const).map(([id, text]) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => onTab(id)}
            className={`h-[35px] rounded-[12px] text-[14px] font-semibold ${tab === id ? "btn-glow !text-white" : "border border-cyan/20 bg-[#0a1c31] text-ink"}`}>
            {text}
          </button>
        ))}
      </div>
      {tab === "feed" ? (
        <div className="scroll mt-3 min-h-0 flex-1 overflow-y-auto px-1"><Feed data={data} /></div>
      ) : (
        <>
          <ul className="mt-[10px] space-y-[3px]" aria-label="Employees">
            {members.map((m) => (
              <li key={m.key}>
                <button type="button" onClick={() => onPick(m.key)} aria-pressed={picked?.key === m.key} aria-label={`Select ${m.title}`}
                  className={`flex h-[54px] w-full items-center gap-[10px] rounded-[10px] border bg-[#0a1b30]/80 px-[8px] text-left ${picked?.key === m.key ? "border-cyan/70 shadow-[0_0_14px_rgba(0,191,255,0.35)]" : "border-cyan/20 hover:border-cyan/50"}`}>
                  <span className="shrink-0 [&>*]:!h-[44px] [&>*]:!w-[44px]"><Person name={m.name} initials={m.initials} colour={m.colour} photo={m.photo || artOf("office", m.key)} size="md" /></span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center justify-between gap-2">
                      <span className="truncate font-display text-[14px] font-bold leading-tight">{m.title}</span>
                      <Pill m={m} meeting={inMeeting.includes(m.key)} />
                    </span>
                    <span className="mt-[3px] flex items-center gap-[10px]">
                      <span className="h-[8px] flex-1 overflow-hidden rounded-full bg-white/10">
                        <span className="block h-full rounded-full" style={{ width: `${m.progress ?? 0}%`, background: "linear-gradient(90deg,#19d3ff,#7ff0ff)", boxShadow: "0 0 8px #19d3ff" }} />
                      </span>
                      <span className="w-[38px] shrink-0 text-right text-[14px] font-medium">{m.progress === null ? "-" : `${m.progress}%`}</span>
                    </span>
                  </span>
                </button>
              </li>
            ))}
            {members.length === 0 && <li><Empty>The team is not running.</Empty></li>}
          </ul>
          <h3 className="mt-[14px] border-t border-cyan/25 px-[2px] pb-[7px] pt-[12px] font-display text-[16px] font-bold leading-none">Selected Employee Details</h3>
          <div className="min-h-[400px] flex-1">{picked && <Panel key={picked.key} member={picked} />}</div>
        </>
      )}
    </aside>
  );
}

import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Face } from "../components/Face";
import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { PillTabs } from "../components/PillTabs";
import { Toast } from "../components/Tabs";
import { Card, Empty } from "../components/ui";
import { tint } from "../lib/tint";
import { useLive } from "../lib/live";
import { poseOf } from "../lib/office";
import { useResource } from "../lib/resource";
import type { TeamCardData, TeamData } from "../lib/workTypes";
import { MemberModal } from "./office/MemberModal";
import { Employee } from "./team/Employee";
import { EnabledSwitch } from "./team/EnabledSwitch";
import type { Note } from "./team/EnabledSwitch";
import { StateChip } from "./team/parts";

/** A small glowing tile for a stat line on the card: an icon in the member's colour. */
function Mini({ d, tone }: { d: string; tone: string }) {
  return (
    <span aria-hidden className="grid h-7 w-7 shrink-0 place-items-center rounded-lg border" style={{ borderColor: `${tone}88`, background: `${tone}22`, color: tone, boxShadow: `0 0 10px ${tone}55` }}>
      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d={d} /></svg>
    </span>
  );
}

function MemberCard({ m, open, report, after }: { m: TeamCardData; open: () => void; report: (note: Note) => void; after: () => void }) {
  const tone = m.colour || "#00BFFF";
  const on = m.enabled !== false;
  return (
    <div className="relative h-full">
    <button
      type="button"
      onClick={open}
      className="glass flex h-full w-full flex-col items-center px-5 pb-5 pt-7 text-center hover:brightness-110"
      aria-label={`${m.name}, ${m.title}`}
      style={tint(tone)}
    >
      <span className="rounded-full p-1" style={{ background: `linear-gradient(145deg, ${tone}, #895CFF)`, boxShadow: `0 0 26px ${tone}99` }}>
        <Face who={m} photo={m.photo} size="hero" />
      </span>
      <p className="mt-4 font-display text-[clamp(1.5rem,1.8vw,2.25rem)] font-extrabold">{m.name.split(" ")[0]}</p>
      <p className="min-h-[2.75rem] text-[15px] leading-snug text-ink/90">{m.title}</p>
      <div className="mt-3"><StateChip state={m.state} /></div>
      <div className="mt-auto flex w-full items-center justify-between gap-3 border-t border-white/10 pt-4 text-[15px]">
        <span className="flex items-center gap-2"><Mini d="M9 12l2 2 4-4M12 21a9 9 0 100-18 9 9 0 000 18z" tone="#00BFFF" />{m.open} Active {m.open === 1 ? "Task" : "Tasks"}</span>
        <span className="flex items-center gap-2"><Mini d="M4 18l6-6 4 4 6-8M15 8h5v5" tone="#20D98A" />Efficiency {m.success_rate === null ? "-" : `${m.success_rate}%`}</span>
      </div>
      {!on && <p className="mt-2 text-xs text-[#8FA6FF]">Switched off{m.disabled_reason ? `: ${m.disabled_reason}` : ""}. Queued work waits.</p>}
    </button>
    <span className="absolute right-4 top-4"><EnabledSwitch who={m} enabled={on} report={report} after={after} compact /></span>
    </div>
  );
}

export function Team() {
  const key = useParams()["*"]?.split("/")[0] ?? "";
  const { overview } = useLive();
  const [bump, setBump] = useState(0);
  const [note, setNote] = useState<Note | null>(null);
  const [opened, setOpened] = useState("");
  const cue = `${overview?.last_event_id ?? 0}:${bump}`;
  const { data, error, loading } = useResource<TeamData>(key ? null : "/api/team", cue, 30_000);
  useEffect(() => {
    if (!note) return;
    const timer = window.setTimeout(() => setNote(null), 5000);
    return () => window.clearTimeout(timer);
  }, [note]);
  if (key) return <><OfficeBackdrop /><Employee id={key} /></>;
  // The chief is the core, not a team card (as on the Command Center).
  const members = (data?.members ?? []).filter((m) => m.key !== "chief");
  const shown = members.find((m) => m.key === opened);
  return (
    <div className="space-y-4">
      <OfficeBackdrop />
      {!data ? (
        <Card title="Team"><Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty></Card>
      ) : !members.length ? (
        <Card title="Team"><Empty>The team is not running.</Empty></Card>
      ) : (
        <div className="space-y-5">
        <PillTabs label="Team" tabs={[["all", `All Team (${members.length})`] as const]} value="all" onPick={() => undefined} />
        <ul className="grid items-stretch gap-5 sm:grid-cols-2 xl:grid-cols-4">
          {members.map((m) => <li key={m.key} className="h-full"><MemberCard m={m} open={() => setOpened(m.key)} report={setNote} after={() => setBump((n) => n + 1)} /></li>)}
        </ul>
        </div>
      )}
      {shown && <MemberModal member={{ ...shown, pose: poseOf({ state: shown.state, jobStatus: shown.current?.status }) }} onClose={() => setOpened("")} />}
      <Toast note={note} />
    </div>
  );
}

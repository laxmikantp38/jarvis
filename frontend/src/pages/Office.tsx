import { useState } from "react";
import type { ReactNode } from "react";
import { Card } from "../components/ui";
import { systemHealth } from "../lib/health";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import type { OwnerState } from "../components/fx/OwnerHere";
import { OfficeCamera } from "./office/Camera";
import { MemberModal } from "./office/MemberModal";
import { Picture } from "./office/Picture";
import { Rail } from "./office/Rail";
import type { RailTab } from "./office/Rail";
import { useOffice } from "./office/data";
import { useMeeting } from "./office/meeting";

const ACTION = "flex h-[35px] items-center justify-center gap-[10px] rounded-full border border-cyan/40 bg-[#07182c]/85 text-[14px] font-medium shadow-[0_0_12px_rgba(0,191,255,0.18)] hover:bg-cyan/15 aria-pressed:border-cyan aria-pressed:bg-cyan/20 aria-pressed:shadow-[0_0_18px_rgba(0,191,255,0.55)]";

function Svg({ d }: { d: string }) {
  return (
    <svg aria-hidden width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className="text-cyan">
      <path d={d} />
    </svg>
  );
}

const ICONS = {
  office: "M4 21V6l8-3 8 3v15M9 21v-5h6v5M9 9h2M13 9h2M9 12h2M13 12h2",
  activity: "M4 4h16v16H4zM7 15l4-4 3 3 4-5",
  meeting: "M9 11a3 3 0 100-6 3 3 0 000 6zM3 20c0-3 3-5 6-5s6 2 6 5M16 5a3 3 0 010 6M17 15c2 .5 4 2 4 5",
  owner: "M3 8l4 4 5-7 5 7 4-4-2 11H5z",
  staff: "M9 11a3 3 0 100-6 3 3 0 000 6zM3 20c0-3 3-5 6-5s6 2 6 5M17 8a3 3 0 010 6M18 15c2 .5 3 2 3 5",
  tasks: "M6 4h12v16H6zM9 3h6v3H9zM9 13l2 2 4-4",
  clock: "M12 21a9 9 0 100-18 9 9 0 000 18zM12 7v5l3 2",
  pulse: "M3 12h4l2-6 4 12 2-6h6",
};

function Stat({ icon, children }: { icon: keyof typeof ICONS; children: ReactNode }) {
  return (
    <p className="flex items-center justify-center gap-[14px] text-[18px]">
      <svg aria-hidden width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="#19d3ff" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d={ICONS[icon]} /></svg>
      <span>{children}</span>
    </p>
  );
}

/** The Virtual Office as the design: the picture with live status bars, the camera, the Live Operations rail and the totals. A click on anybody opens their details. */
export function Office() {
  const { overview, members } = useOffice();
  const { error, checks, connected, lastEvent } = useLive();
  const presence = useResource<{ state: OwnerState }>("/api/presence", null, 15_000);
  const { meeting, busy: meetingBusy, toggle: toggleMeeting } = useMeeting();
  const [rail, setRail] = useState<RailTab>("overview");
  const [room, setRoom] = useState<{ which: "owner" | "meeting" | ""; n: number }>({ which: "", n: 0 });
  const health = overview ? systemHealth({ online: overview.online, connected, error, checks }) : null;
  const [selected, setSelected] = useState("");
  const picked = members.find((m) => m.key === selected) ?? null;
  const go = (which: "owner" | "meeting" | "") => setRoom((r) => ({ which, n: r.n + 1 }));
  const k = overview?.kpis;

  return (
    <div className="relative grid gap-3 lg:block lg:h-[max(640px,calc(100vh/var(--zoom,1)-176px))]">
      <div className="flex flex-col gap-3 lg:absolute lg:inset-x-0 lg:bottom-[59px] lg:top-0 lg:flex-row lg:gap-0">
        <div className="relative min-w-0 lg:flex-1">
          {!overview ? (
            <Card title="Office"><p className="py-3 text-sm text-ink-dim">Loading...</p></Card>
          ) : (
            <Picture members={members} name={overview.name} picked={picked?.key ?? ""} onPick={setSelected} room={room.which} nonce={room.n} meeting={meeting} signal={lastEvent} paused={Boolean(overview.paused)} owner={presence.data ? { state: presence.data.state, name: overview.owner || "Owner" } : null}>
              {overview.company?.name && (
                <p className="pointer-events-none absolute left-[15px] top-[7px] z-10 hidden leading-none lg:block" aria-label="Company">
                  <b className="block font-display text-[21px] font-extrabold tracking-[0.14em] text-white [text-shadow:0_0_14px_rgba(0,191,255,0.8)]">{overview.company.name.toUpperCase()}</b>
                  <span className="mt-1 block text-[10px] uppercase tracking-[0.2em] text-cyan">{overview.company.tagline}</span>
                </p>
              )}
              <OfficeCamera owner={overview.owner || "Owner"} now={overview.now} zone={overview.zone} />
            </Picture>
          )}
          <div className="flex flex-wrap justify-center gap-[15px] py-2 lg:absolute lg:inset-x-0 lg:top-[5px] lg:flex-nowrap lg:py-0" role="group" aria-label="Office views">
            <button type="button" className={`${ACTION} lg:w-[163px]`} aria-pressed={room.which === ""} onClick={() => { go(""); setRail("overview"); }}><Svg d={ICONS.office} />Office View</button>
            <button type="button" className={`${ACTION} lg:w-[184px]`} aria-pressed={rail === "feed"} onClick={() => setRail("feed")}><Svg d={ICONS.activity} />Employee Activity</button>
            <button type="button" className={`${ACTION} lg:w-[176px]`} disabled={meetingBusy} aria-pressed={Boolean(meeting)} title={meeting ? "End the team meeting" : "Call the team to the lounge"} onClick={() => { go("meeting"); void toggleMeeting(); }}><Svg d={ICONS.meeting} />{meeting ? "End meeting" : "Call meeting"}</button>
            <button type="button" className={`${ACTION} lg:w-[170px]`} onClick={() => go("owner")}><Svg d={ICONS.owner} />Owner&apos;s Cabin</button>
          </div>
        </div>
        <div className="lg:w-[327px] lg:shrink-0">
          {overview ? (
            <Rail data={overview} members={members} picked={picked} onPick={setSelected} live={connected} tab={rail} onTab={setRail} inMeeting={meeting?.attendees ?? []} />
          ) : (
            <Card title="Live Operations"><p className="text-sm text-ink-dim">Loading...</p></Card>
          )}
        </div>
      </div>

      {picked && <MemberModal member={picked} onClose={() => setSelected("")} />}

      {k && (
        <div className="grid grid-cols-2 divide-x divide-white/10 rounded-[18px] border border-cyan/50 bg-[#061426]/90 py-3 shadow-[0_0_20px_rgba(0,191,255,0.2),inset_0_0_24px_rgba(0,191,255,0.06)] lg:absolute lg:bottom-0 lg:left-[15px] lg:right-[12px] lg:h-[51px] lg:grid-cols-4 lg:py-0 lg:[&>p]:h-full" aria-label="Office totals">
          <Stat icon="staff"><b className="font-medium text-ok">{overview?.online ? members.length : 0}</b> AI Employees Online</Stat>
          <Stat icon="tasks"><b className="font-medium">{k.active}</b> Active Tasks</Stat>
          <Stat icon="clock"><b className="font-medium">{k.approvals}</b> Awaiting Approval</Stat>
          <Stat icon="pulse">System Health <b className="font-bold text-ok">{health?.percent == null ? "-" : `${health.percent}%`}</b></Stat>
        </div>
      )}
    </div>
  );
}

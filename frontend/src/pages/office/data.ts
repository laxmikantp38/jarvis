import { useEffect, useMemo, useRef, useState } from "react";
import { useLive } from "../../lib/live";
import { FLASH_MS, cabinKeys, poseOf } from "../../lib/office";
import type { CabinKey, Pose } from "../../lib/office";
import { useResource } from "../../lib/resource";
import { progressOf } from "../../lib/tasks";
import type { TeamData } from "../../lib/workTypes";

export interface OfficeMember {
  key: CabinKey;
  name: string;
  title: string;
  initials: string;
  colour: string;
  photo: string;
  pose: Pose;
  /** The current job's title, else what presence says they are doing; empty when nothing. */
  task: string;
  /** Percent of the step budget, only when there is a current job. */
  progress: number | null;
}

/** What the details window needs to know about somebody; the rest it reads itself. */
export type Shown = Pick<OfficeMember, "name" | "title" | "initials" | "colour" | "photo" | "pose"> & { key: string };

/** Who just finished or failed something: shown for a few seconds, from the event stream only. */
export function useFlashes(): Record<string, "completed" | "failed"> {
  const { lastEvent } = useLive();
  const [flashes, setFlashes] = useState<Record<string, "completed" | "failed">>({});
  const timers = useRef(new Map<string, number>());
  useEffect(() => {
    if (!lastEvent || !lastEvent.member) return;
    const kind = lastEvent.type === "task.completed" ? "completed" : lastEvent.type === "task.failed" ? "failed" : null;
    if (!kind) return;
    const who = lastEvent.member;
    window.clearTimeout(timers.current.get(who));
    setFlashes((now) => ({ ...now, [who]: kind }));
    // Not cleared by the next event (agent.completed follows at once): only a newer flash of the same member or unmount.
    timers.current.set(who, window.setTimeout(() => {
      timers.current.delete(who);
      setFlashes((now) => {
        const { [who]: _gone, ...rest } = now;
        return rest;
      });
    }, FLASH_MS));
  }, [lastEvent]);
  useEffect(() => {
    const held = timers.current;
    return () => held.forEach((id) => window.clearTimeout(id));
  }, []);
  return flashes;
}

/** The office's one source: the overview for presence, the Team API for current jobs, events for the brief poses. */
export function useOffice() {
  const { overview } = useLive();
  const cue = overview?.last_event_id ?? 0;
  const team = useResource<TeamData>("/api/team", cue, 30_000);
  const flashes = useFlashes();

  const members = useMemo<OfficeMember[]>(() => {
    const cards = overview?.team ?? [];
    return cabinKeys(cards.map((c) => c.key)).flatMap((key) => {
      const card = cards.find((c) => c.key === key);
      if (!card) return [];
      const full = team.data?.members?.find((m) => m.key === key);
      const current = full?.current ?? null;
      const state = full?.state ?? card.state;
      return [{
        key,
        name: card.name,
        title: card.title,
        initials: card.initials,
        colour: card.colour,
        photo: full?.photo ?? "",
        pose: poseOf({ state, jobStatus: current?.status, flash: flashes[key] ?? null }),
        task: current?.title ?? (full?.doing || card.doing),
        progress: current ? progressOf(current) : null,
      }];
    });
  }, [overview, team.data, flashes]);

  const chief = overview?.team.find((m) => m.key === "chief");
  return {
    overview,
    members,
    chiefState: chief?.state ?? "idle",
    chiefTitle: chief?.title ?? "",
    loading: !overview,
  };
}

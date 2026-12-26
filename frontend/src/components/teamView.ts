import { useEffect } from "react";
import { isUnread, type ThreadLive } from "../lib/talkLive";
import { TEAM, markSeen } from "../lib/talkTarget";
import type { Pickable } from "./MemberPicker";

/** Three heads in cyan on the panel's navy: the picture of the team chat in the picker and header. */
const TEAM_ICON =
  "data:image/svg+xml," +
  encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" fill="#0b1a2e"/>` +
      `<g fill="#00BFFF"><circle cx="16" cy="12" r="4.2"/><path d="M8.6 25.5a7.4 7.4 0 0114.8 0z"/></g>` +
      `<g fill="#00BFFF" fill-opacity=".55"><circle cx="8.5" cy="14" r="3"/><circle cx="23.5" cy="14" r="3"/>` +
      `<path d="M2.8 24.5a5.7 5.7 0 018.4-5 9 9 0 00-2.6 5zM29.2 24.5a5.7 5.7 0 00-8.4-5 9 9 0 012.6 5z"/></g></svg>`,
  );

export const TEAM_PICK: Pickable = { key: TEAM, name: "Team", initials: "All", colour: "#00BFFF", photo: TEAM_ICON };

interface View {
  /** Who the panel's header shows: the picked member, or the team. */
  picked?: Pickable;
  /** The picker's entries: the team first, then each member. */
  choices: Pickable[];
  /** Each line's speaker, in the team chat; one thread uses `picked` for all its lines. */
  speakers?: Pickable[];
  talkingTo: string;
  placeholder: string;
  title: string;
  state: string;
  /** Who is typing right now, or empty. */
  typing: string;
  dots: Record<string, boolean>;
}

/**
 * What the conversation panel shows for the pick: one member's thread, or the team chat (every
 * thread as one). What is on screen counts as read: in the team chat, every thread.
 */
export function useChatView({
  member,
  people,
  cards,
  threads,
  watching,
  name,
}: {
  member: string;
  people: Pickable[];
  cards?: { key: string; title: string; state: string }[];
  threads: Record<string, ThreadLive>;
  watching: boolean;
  name: string;
}): View {
  const team = member === TEAM;
  const shown = team ? people.map((m) => m.key) : [member];
  const seen = shown.map((key) => `${key}:${threads[key]?.last ?? 0}`).join(",");
  useEffect(() => {
    if (!watching) return;
    for (const key of shown) if (threads[key]) markSeen(key, threads[key].last);
    // `seen` stands for `shown` and `threads`: it changes exactly when they need marking again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [watching, seen]);
  const dots: Record<string, boolean> = Object.fromEntries(
    people.map((m) => [m.key, isUnread(threads[m.key], m.key, watching && (team || m.key === member))]),
  );
  dots[TEAM] = !(watching && team) && people.some((m) => dots[m.key]);
  const card = cards?.find((m) => m.key === member);
  if (team) {
    const busy = people.filter((m) => threads[m.key]?.busy).map((m) => m.name);
    const example = people.find((m) => m.key !== "chief")?.name.split(" ")[0];
    return {
      picked: TEAM_PICK,
      choices: [TEAM_PICK, ...people],
      speakers: people,
      talkingTo: "the team",
      placeholder: example ? `Message the team, or start with a name: "${example}, …"` : "Message the team…",
      title: "Everyone in one chat",
      state: "",
      typing: busy.join(" and "),
      dots,
    };
  }
  const talkingTo = member === "chief" ? name || "me" : (people.find((m) => m.key === member)?.name ?? member);
  return {
    picked: people.find((m) => m.key === member),
    choices: [TEAM_PICK, ...people],
    talkingTo,
    placeholder: `Message ${talkingTo}…`,
    title: card?.title ?? "",
    state: card?.state ?? "",
    typing: threads[member]?.busy ? talkingTo : "",
    dots,
  };
}

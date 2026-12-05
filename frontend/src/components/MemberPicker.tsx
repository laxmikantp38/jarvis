import { Person } from "./Person";

export interface Pickable {
  key: string;
  name: string;
  initials: string;
  colour: string;
  photo?: string;
}

/** Who the owner is talking to: the chief and the four employees as round avatars; a dot marks a new message. */
export function MemberPicker({
  members,
  picked,
  unread,
  onPick,
}: {
  members: Pickable[];
  picked: string;
  unread: Record<string, boolean>;
  onPick: (key: string) => void;
}) {
  return (
    <div role="group" aria-label="Talking to" className="flex items-center gap-2 border-b border-white/10 bg-black/10 px-4 py-2">
      {members.map((m) => (
        <button
          key={m.key}
          type="button"
          title={m.name}
          aria-label={m.name}
          aria-pressed={m.key === picked}
          onClick={() => onPick(m.key)}
          className={`relative rounded-full p-0.5 transition ${m.key === picked ? "bg-cyan/50 shadow-[0_0_14px_rgba(0,191,255,0.8)]" : "opacity-70 hover:scale-105 hover:opacity-100"}`}
        >
          <Person name={m.name} initials={m.initials} colour={m.colour} photo={m.photo} size="sm" />
          {unread[m.key] && (
            <span role="status" aria-label={`${m.name} has a new message`} className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full bg-cyan shadow-[0_0_8px_rgba(0,191,255,0.9)]" />
          )}
        </button>
      ))}
    </div>
  );
}

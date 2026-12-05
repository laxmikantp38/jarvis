import { useState } from "react";
import { artOf } from "../lib/office";
import { useResource } from "../lib/resource";
import { Person } from "./Person";

/** Cast photos by employee key, from the team list (empty until the owner casts one). */
export function usePhotos(): Map<string, string> {
  const team = useResource<{ members?: { key: string; photo: string }[] }>("/api/team", null, 120_000);
  return new Map((team.data?.members ?? []).filter((m) => m.photo).map((m) => [m.key, m.photo]));
}

const SIZE = { sm: "h-7 w-7", md: "h-10 w-10", lg: "h-14 w-14", xl: "h-24 w-24", hero: "h-[7.5rem] w-[7.5rem]" } as const;

/** An employee's portrait from the design (or a cast photo); initials stand in when there is no art. */
export function Face({ who, photo, size = "md" }: {
  who: { key: string; name: string; initials: string; colour: string }; photo?: string; size?: keyof typeof SIZE;
}) {
  const [broken, setBroken] = useState(false);
  const src = photo || artOf("team", who.key);
  if (!src || (broken && !photo)) return <Person name={who.name} initials={who.initials} colour={who.colour} size={size === "hero" ? "xxl" : size} />;
  return (
    <img
      src={src}
      alt={who.name}
      onError={() => setBroken(true)}
      className={`${SIZE[size]} shrink-0 rounded-full object-cover object-top ring-2 ring-cyan/50`}
    />
  );
}

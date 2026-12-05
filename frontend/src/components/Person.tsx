import { useState } from "react";

const SIZES = { sm: "h-7 w-7 text-[10px]", md: "h-10 w-10 text-sm", lg: "h-20 w-20 text-2xl", xl: "h-24 w-24 text-3xl", xxl: "h-28 w-28 text-4xl" };

/** An employee's photo when one is cast, else a designed avatar: initials in a gradient ring on their colour. */
export function Person({ name, initials, colour, photo = "", size = "md" }: {
  name: string; initials: string; colour: string; photo?: string; size?: keyof typeof SIZES;
}) {
  const [broken, setBroken] = useState(false);
  if (photo && !broken) {
    return (
      <img
        src={photo}
        alt={name}
        onError={() => setBroken(true)}
        className={`${SIZES[size]} shrink-0 rounded-full object-cover ring-2 ring-cyan/50`}
      />
    );
  }
  const tone = colour || "#00BFFF";
  return (
    <span
      title={name}
      className={`${SIZES[size]} grid shrink-0 place-items-center rounded-full font-display font-bold text-white`}
      style={{
        background: `radial-gradient(circle at 30% 25%, ${tone}, ${tone}44 70%, #0b1a2e)`,
        boxShadow: `0 0 0 2px ${tone}, 0 0 16px ${tone}88`,
      }}
    >
      {initials}
    </span>
  );
}

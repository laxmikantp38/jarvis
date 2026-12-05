/** The boards' tab strip: a lit underline on the open tab. */
export function Tabs<T extends string>({ label, tabs, value, onPick }: {
  label: string;
  tabs: readonly (readonly [T, string])[];
  value: T;
  onPick: (id: T) => void;
}) {
  return (
    <div role="tablist" aria-label={label} className="scroll flex gap-1 overflow-x-auto border-b border-white/10">
      {tabs.map(([id, text]) => (
        <button
          key={id}
          role="tab"
          aria-selected={value === id}
          onClick={() => onPick(id)}
          className={`shrink-0 rounded-t-lg px-4 py-2 text-sm font-semibold ${value === id ? "bg-cyan/15 text-cyan shadow-[inset_0_-2px_0_#00BFFF]" : "text-ink-dim hover:text-ink"}`}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

/** A transient message in the corner: the result of a card control, good or bad. */
export function Toast({ note }: { note: { ok: boolean; text: string } | null }) {
  if (!note) return null;
  return (
    <p
      role={note.ok ? "status" : "alert"}
      className={`glass fixed bottom-28 right-4 z-50 max-w-sm px-4 py-2 text-sm shadow-lg ${note.ok ? "text-ok" : "text-bad"}`}
    >
      {note.text}
    </p>
  );
}

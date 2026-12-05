/** The boards' tab strip: separate glass pills, the open one lit cyan. Same roles as Tabs, so tests and keyboards work alike. */
export function PillTabs<T extends string>({ label, tabs, value, onPick }: {
  label: string;
  tabs: readonly (readonly [T, string])[];
  value: T;
  onPick: (id: T) => void;
}) {
  return (
    <div role="tablist" aria-label={label} className="scroll flex flex-wrap gap-2">
      {tabs.map(([id, text]) => (
        <button
          key={id}
          role="tab"
          aria-selected={value === id}
          onClick={() => onPick(id)}
          className={`shrink-0 rounded-xl border px-5 py-2 text-sm font-semibold ${
            value === id
              ? "btn-glow border-cyan"
              : "border-cyan/30 bg-navy-900/60 text-ink-dim hover:border-cyan/60 hover:text-ink"
          }`}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

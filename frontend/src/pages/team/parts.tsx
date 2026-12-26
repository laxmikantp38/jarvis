import { money } from "../../components/kit";
import { workspaceColour } from "../../lib/tasks";
import type { TeamCardData } from "../../lib/workTypes";

export function WorkspaceChips({ items }: { items: { key: string; name: string }[] }) {
  return (
    <span className="flex flex-wrap justify-center gap-1">
      {items.map((w) => (
        <span
          key={w.key}
          className="rounded-full px-2 py-0.5 text-[11px] font-semibold"
          style={{ background: `${workspaceColour(w.key)}26`, color: workspaceColour(w.key) }}
        >
          {w.name}
        </span>
      ))}
    </span>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-[11px] text-ink-dim">{label}</dt>
      <dd className="font-display text-2xl font-extrabold">{value}</dd>
    </div>
  );
}

export function EmployeeStats({ m }: { m: TeamCardData }) {
  const spent = m.tokens_today || m.cost_today;
  return (
    <dl className="grid grid-cols-3 gap-2 text-center">
      <Stat label="Tasks done" value={String(m.done)} />
      <Stat label="Failed" value={String(m.failed)} />
      <Stat label="Success rate" value={m.success_rate === null ? "-" : `${m.success_rate}%`} />
      <div className="col-span-3">
        <dt className="text-[11px] text-ink-dim">Tokens and cost today</dt>
        <dd className="text-sm font-semibold">{spent ? `${m.tokens_today.toLocaleString("en-IN")} tokens · ${money(m.cost_today)}` : "none yet"}</dd>
      </div>
    </dl>
  );
}

/** The real presence state as a glowing chip: grey for idle, never "Active". */
const STATE_STYLE: Record<string, { word: string; css: string }> = {
  idle: { word: "Idle", css: "border-white/25 bg-white/10 text-ink-dim" },
  working: { word: "Working", css: "border-ok/60 bg-ok/15 text-ok shadow-[0_0_10px_rgba(32,217,138,0.35)]" },
  thinking: { word: "Planning", css: "border-violet/60 bg-violet/15 text-violet shadow-[0_0_10px_rgba(137,92,255,0.3)]" },
  "waiting on you": { word: "Waiting", css: "border-warn/60 bg-warn/15 text-warn shadow-[0_0_10px_rgba(255,181,71,0.3)]" },
  blocked: { word: "Blocked", css: "border-bad/60 bg-bad/15 text-bad shadow-[0_0_10px_rgba(255,77,94,0.3)]" },
  reviewing: { word: "Reviewing", css: "border-[#FF7AE0]/60 bg-[#FF7AE0]/15 text-[#FF7AE0] shadow-[0_0_10px_rgba(255,122,224,0.3)]" },
  paused: { word: "Paused", css: "border-[#6E8BFF]/60 bg-[#6E8BFF]/15 text-[#8FA6FF] shadow-[0_0_10px_rgba(110,139,255,0.3)]" },
  error: { word: "Error", css: "border-bad/80 bg-bad/25 text-bad shadow-[0_0_12px_rgba(255,77,94,0.5)]" },
};

export function StateChip({ state }: { state: string }) {
  const s = STATE_STYLE[state] ?? { word: state, css: STATE_STYLE.idle.css };
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-4 py-1 text-sm font-semibold ${s.css}`}>
      <span className="h-2 w-2 rounded-full bg-current" />{s.word}
    </span>
  );
}

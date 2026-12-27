import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";

interface Machine { cpu: number; memory: number; disk: number }

/** The colour a load reads as: calm cyan, busy amber, critical red. */
export function loadColour(percent: number): string {
  if (percent >= 90) return "#FF4D5E";
  if (percent >= 75) return "#FFB547";
  return "#19d3ff";
}

function Ring({ label, value }: { label: string; value: number }) {
  const known = Number.isFinite(value);
  const v = known ? Math.max(0, Math.min(100, Math.round(value))) : 0;
  const shown = known ? `${v}%` : "n/a";
  const c = loadColour(v);
  const r = 13;
  const len = 2 * Math.PI * r;
  return (
    <div className="flex items-center gap-1.5" title={known ? `${label} ${v}%` : `${label}: not known`}>
      <svg width="34" height="34" viewBox="0 0 34 34" aria-hidden className="hidden -rotate-90 min-[1700px]:block">
        <circle cx="17" cy="17" r={r} fill="none" stroke="rgba(127,220,255,0.15)" strokeWidth="3.2" />
        <circle
          cx="17"
          cy="17"
          r={r}
          fill="none"
          stroke={c}
          strokeWidth="3.2"
          strokeLinecap="round"
          strokeDasharray={`${(v / 100) * len} ${len}`}
          style={{ transition: "stroke-dasharray .8s ease, stroke .4s", filter: `drop-shadow(0 0 3px ${c})` }}
        />
      </svg>
      <span className="leading-none">
        <span className="block text-[10px] font-semibold uppercase tracking-wider text-ink-dim">{label}</span>
        <span className="block font-display text-[13px] font-bold tabular-nums min-[1700px]:text-[15px]" style={{ color: c }}>{shown}</span>
      </span>
    </div>
  );
}

/** This PC's live load on every page: CPU, memory and the system disk, from the overview. */
export function MachineMeter() {
  const { overview } = useLive();
  // A light read every few seconds; the overview's own figure until the first one lands.
  const live = useResource<Machine>("/api/machine", null, 5000);
  const m = typeof live.data?.cpu === "number" ? live.data : overview?.machine;
  if (!m) return null;
  return (
    <div role="group" aria-label="This PC" data-testid="machine-meter" className="hidden h-[52px] shrink-0 items-center gap-1.5 rounded-2xl border border-cyan/40 bg-[#0b1a2e]/80 px-2 py-1 min-[1700px]:gap-3 shadow-[0_0_14px_rgba(0,191,255,0.2)] backdrop-blur xl:flex">
      <Ring label="CPU" value={m.cpu} />
      <Ring label="RAM" value={m.memory} />
      <Ring label="Disk" value={m.disk} />
    </div>
  );
}

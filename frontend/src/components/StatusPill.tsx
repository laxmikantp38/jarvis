/** The top bar's status pill: "System Online" in green, "Paused" or "Running with limits" in amber. */
export function StatusPill({ healthy, paused, passed, total }: { healthy: boolean; paused: boolean; passed: number; total: number }) {
  const good = healthy && !paused;
  return (
    <span
      title={paused ? "Paused: the schedule, the marketing run and new jobs are on hold" : `${passed} of ${total} checks passing`}
      className={`hidden items-center gap-2 rounded-xl border px-3.5 py-2 text-sm font-semibold sm:flex ${good ? "border-ok/60 bg-ok/10 text-ok shadow-[0_0_16px_rgba(32,217,138,0.35)]" : "border-warn/60 bg-warn/10 text-warn shadow-[0_0_16px_rgba(255,181,71,0.3)]"}`}
    >
      <span className="h-2.5 w-2.5 rounded-full bg-current shadow-[0_0_8px_currentColor]" />
      {paused ? "Paused" : healthy ? "System Online" : "Running with limits"}
    </span>
  );
}

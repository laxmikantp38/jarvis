import { useState } from "react";
import { CHIP, ChipIcon, POPOVER } from "./Chip";
import { AGAIN, emergencyStop } from "./emergency";

/** One press, no question first: everything that is running stops. */
export function EmergencyStop() {
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");

  const stop = async () => {
    if (busy) return;
    setBusy(true);
    const result = await emergencyStop();
    setBusy(false);
    setSaid(result.ok ? `${result.message} ${AGAIN}` : result.message);
  };

  return (
    <div className="relative">
      <button
        type="button"
        data-testid="emergency-stop"
        aria-label="Emergency stop"
        title="Emergency stop: stops the voice, music, running actions and every open job"
        disabled={busy}
        onClick={() => void stop()}
        className={`${CHIP} border-bad bg-bad/25 text-white shadow-[0_0_12px_rgba(255,77,94,0.45)] hover:bg-bad/45 disabled:opacity-50`}
      >
        <ChipIcon d="M8 3h8l5 5v8l-5 5H8l-5-5V8zM9 9h6v6H9z" />
        <span className="text-[9px] font-semibold uppercase">Emergency</span>
        <span className="text-[11px] font-bold">Stop</span>
      </button>
      {said && (
        <div role="status" className={`${POPOVER} flex w-80 items-start gap-2 !text-xs`}>
          <span className="min-w-0 flex-1">{said}</span>
          <button type="button" aria-label="Dismiss" className="text-ink-dim hover:text-ink" onClick={() => setSaid("")}>×</button>
        </div>
      )}
    </div>
  );
}

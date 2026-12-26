import { useState } from "react";
import { change } from "../lib/api";
import { useResource } from "../lib/resource";

export interface RoleBody {
  role: "active" | "standby" | "checking";
  setting: string;
  computer: string;
}

const LOOK: Record<RoleBody["role"], { label: string; style: string }> = {
  active: { label: "Main computer", style: "border-ok/60 bg-ok/10 text-ok" },
  standby: { label: "Standby", style: "border-white/25 bg-white/5 text-ink-dim" },
  checking: { label: "Checking", style: "border-warn/60 bg-warn/10 text-warn" },
};

export const TAKE_OVER_CONFIRM =
  "Make this the main computer? The other one stands by, and this one reads Telegram, runs the schedule and publishes. " +
  "Each computer keeps its own database for now: tasks, alarms, approvals and history on the other computer do not come across.";

/** Whether this computer is the main one, and the button that makes it so. */
export function RoleSwitch() {
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const [waiting, setWaiting] = useState(false);
  const role = useResource<RoleBody>("/api/system/role", null, waiting ? 3000 : 15_000);
  const current = role.data;

  if (!current || !(current.role in LOOK)) return null;
  if (waiting !== (current.role === "checking")) setWaiting(current.role === "checking");
  const look = LOOK[current.role];

  const takeOver = async () => {
    if (busy || !window.confirm(TAKE_OVER_CONFIRM)) return;
    setBusy(true);
    const result = await change("POST", "/api/system/role/take-over", {});
    setBusy(false);
    setSaid(result.message);
    role.reload();
  };

  return (
    <div className="relative flex items-center gap-2">
      <span data-testid="role" data-role={current.role} title={said || current.computer} className={`whitespace-nowrap rounded-xl border px-3 py-2 text-sm font-semibold ${look.style}`}>
        {look.label}
      </span>
      {current.role === "standby" && (
        <button type="button" disabled={busy} onClick={() => void takeOver()} className="rounded-xl border border-cyan/40 bg-[#0b1a2e] px-3 py-2 text-sm font-medium hover:border-cyan disabled:cursor-not-allowed disabled:opacity-40">
          Make this the main computer
        </button>
      )}
      {said && (
        <div role="status" className="absolute right-0 top-full z-30 mt-2 flex w-80 items-start gap-2 rounded-xl border border-cyan/30 bg-[#0b1a2e] p-3 text-xs text-ink shadow-[0_0_18px_rgba(0,191,255,0.25)]">
          <span className="min-w-0 flex-1">{said}</span>
          <button type="button" aria-label="Dismiss" className="text-ink-dim hover:text-ink" onClick={() => setSaid("")}>
            ×
          </button>
        </div>
      )}
    </div>
  );
}

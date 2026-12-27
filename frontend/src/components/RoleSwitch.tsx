import { useState } from "react";
import { change } from "../lib/api";
import { useResource } from "../lib/resource";
import { Chip, ITEM, type Tone } from "./status/Chip";

export interface RoleBody {
  role: "active" | "standby" | "checking";
  setting: string;
  computer: string;
}

const LOOK: Record<RoleBody["role"], { value: string; label: string; tone: Tone }> = {
  active: { value: "Main", label: "Main computer", tone: "ok" },
  standby: { value: "Standby", label: "Standby", tone: "dim" },
  checking: { value: "Checking", label: "Checking", tone: "warn" },
};
const ICON = "M4 4h16v12H4zM2 20h20";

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
    <Chip caption="Computer" value={look.value} detail={look.label.toLowerCase()} icon={ICON} tone={look.tone} testid="role" data={{ "data-role": current.role }} said={said} onDismiss={() => setSaid("")}>
      {(close) => (
        <>
          <p className="font-semibold">{look.label}</p>
          {current.computer && <p className="break-all text-xs text-ink-dim">{current.computer}</p>}
          {current.role === "standby" && (
            <button type="button" disabled={busy} onClick={() => { close(); void takeOver(); }} className={`${ITEM} mt-2 border border-cyan/40 font-medium`}>
              Make this the main computer
            </button>
          )}
        </>
      )}
    </Chip>
  );
}

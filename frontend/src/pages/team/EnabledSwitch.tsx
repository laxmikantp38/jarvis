import { useState } from "react";
import { Switch } from "../../components/Switch";
import { change } from "../../lib/api";

export type Note = { ok: boolean; text: string };

/**
 * Switch an employee on or off through the guarded endpoint. Off: no new work reaches them and
 * their queued work waits. The server decides; a refusal (the Chief of Staff cannot be switched off) is shown.
 */
export function EnabledSwitch({ who, enabled, report, after, compact = false }: {
  who: { key: string; name: string };
  enabled: boolean;
  report: (note: Note) => void;
  after: () => void;
  compact?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const first = who.name.split(" ")[0];
  const flip = async () => {
    if (busy) return;
    let reason = "";
    if (enabled) {
      if (!window.confirm(`Switch ${first} off? No new work will reach them; their queued work waits.`)) return;
      reason = window.prompt("Why? (optional)", "") ?? "";
    }
    setBusy(true);
    const result = await change("POST", `/api/team/${encodeURIComponent(who.key)}/enabled`, { enabled: !enabled, reason });
    setBusy(false);
    report({ ok: result.ok, text: result.message });
    after();
  };
  return (
    <span className="inline-flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
      <Switch on={enabled} label={`${first} ${enabled ? "on" : "off"}: switch ${enabled ? "off" : "on"}`} onFlip={() => void flip()} busy={busy} />
      {!compact && <span className={`text-xs font-semibold ${enabled ? "text-ok" : "text-[#8FA6FF]"}`}>{enabled ? "On" : "Off"}</span>}
    </span>
  );
}

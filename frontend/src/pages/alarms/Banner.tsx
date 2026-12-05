import { useLocation } from "react-router-dom";
import { useLive } from "../../lib/live";
import { useResource } from "../../lib/resource";
import type { AlarmsDoc } from "../../lib/alarms";
import { RingingList } from "./Ringing";

const POLL_MS = 30_000;
const MAX_SHOWN = 3;

/**
 * An alarm that went off while any page is open: it floats over the page until it is
 * answered. The Alarms page itself shows the same list, so the banner stays out of its way.
 */
export function AlarmBanner() {
  const { lastEvent } = useLive();
  const onAlarms = useLocation().pathname.startsWith("/alarms");
  const cue = lastEvent?.type.startsWith("alarm.") ? lastEvent.id : null;
  const { data, reload } = useResource<AlarmsDoc>(onAlarms ? null : "/api/alarms", cue, POLL_MS);
  // Anything but a real alarms document (a failed or odd answer) shows nothing rather than breaking the page.
  // A Telegram alarm is answered in Telegram, so only the ones meant for this screen float over it.
  const ringing =
    data && Array.isArray(data.alarms)
      ? data.alarms.filter((a) => a.ringing && a.enabled && !a.channel.startsWith("telegram")).slice(0, MAX_SHOWN)
      : [];
  if (onAlarms || !data || !ringing.length) return null;
  return (
    <div role="alert" className="fixed inset-x-4 top-20 z-50 mx-auto max-w-2xl rounded-2xl bg-navy-950 p-2 shadow-2xl ring-1 ring-bad/40">
      <RingingList rows={ringing} snooze={data.snooze_minutes} done={reload} />
    </div>
  );
}

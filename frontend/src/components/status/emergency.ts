import { change, type Change } from "../../lib/api";
import { setVoiceMuted, voiceNow } from "../../lib/useHandsFree";

export const AGAIN = "Turning on again is separate: System, then Turn on; Mic, then Unmute.";

/**
 * The emergency stop: the service pauses everything, cancels open jobs and stops media and browser
 * actions; the voice is muted as well, so nothing keeps talking or listening.
 */
export async function emergencyStop(): Promise<Change> {
  const voice = voiceNow();
  const [stopped, quiet] = await Promise.all([
    change("POST", "/api/system/stop", { confirm: true }),
    voice.enabled && !voice.muted ? setVoiceMuted(true) : Promise.resolve(true),
  ]);
  const unmuted = quiet ? "" : " The voice could not be muted.";
  return { ...stopped, ok: stopped.ok && quiet, message: `${stopped.message}${unmuted}` };
}

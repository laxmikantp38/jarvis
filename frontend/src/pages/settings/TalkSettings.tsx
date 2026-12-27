import { useEffect, useState } from "react";
import { getJson } from "../../lib/api";
import type { VoiceSetup } from "./Voice";

const FIELD = "rounded-lg border border-white/10 bg-navy-800/70 px-3 py-2 text-sm";

function MicTest() {
  const [on, setOn] = useState(false);
  const [reading, setReading] = useState<{ listening: boolean; level: number } | null>(null);

  useEffect(() => {
    if (!on) return;
    const read = () =>
      void getJson("/api/voice/setup/level")
        .then((found) => setReading(found as { listening: boolean; level: number }))
        .catch(() => setReading(null));
    read();
    const every = window.setInterval(read, 200);
    return () => window.clearInterval(every);
  }, [on]);

  return (
    <div className="space-y-2">
      <button type="button" className="text-sm font-semibold text-cyan hover:underline" onClick={() => setOn(!on)}>
        {on ? "Stop mic test" : "Test the microphone"}
      </button>
      {on && (
        <>
          <meter className="block h-4 w-full max-w-md" min={0} max={1} value={reading?.level ?? 0} aria-label="Microphone level" />
          <p className="text-[11px] text-ink-dim">
            {reading && !reading.listening ? "The mic is closed. Unmute it to test." : "Speak and watch the bar. Nothing is recorded."}
          </p>
        </>
      )}
    </div>
  );
}

/** How a talk behaves: interruption, the follow-up time, sounds, quiet hours and a mic test. */
export function TalkSettings({ data, save }: { data: VoiceSetup; save: (talk: object) => void }) {
  const talk = data.talk;
  const [seconds, setSeconds] = useState(talk?.follow_up_s ?? 15);
  const [hours, setHours] = useState(talk?.quiet_hours ?? "");
  if (!talk) return null;
  const interrupt = talk.barge_in === "auto" ? "auto" : talk.barge_in ? "on" : "off";
  const commitSeconds = () => {
    const wanted = Math.min(60, Math.max(5, Math.round(seconds) || 15));
    setSeconds(wanted);
    if (wanted !== talk.follow_up_s) save({ follow_up_s: wanted });
  };
  return (
    <section aria-label="Talking" className="space-y-3">
      <h3 className="text-sm font-semibold">Talking</h3>
      <label className="flex flex-wrap items-center gap-3 text-sm">
        Speaking over the voice stops it
        <select aria-label="Interruption" className={FIELD} value={interrupt}
          onChange={(e) => save({ barge_in: e.target.value === "auto" ? "auto" : e.target.value === "on" })}>
          <option value="auto">Automatic</option>
          <option value="on">Always</option>
          <option value="off">Never</option>
        </select>
      </label>
      {data.echo && !data.echo.available && <p className="text-xs text-warn">{data.echo.problem || "Echo cancellation is unavailable."}</p>}
      {data.resume && <p className="text-xs text-warn">{data.resume}</p>}
      <label className="flex flex-wrap items-center gap-3 text-sm">
        Follow-up time (seconds)
        <input type="number" min={5} max={60} className={`${FIELD} w-24`} value={seconds} aria-label="Follow-up time"
          onChange={(e) => setSeconds(Number(e.target.value))} onBlur={commitSeconds}
          onKeyDown={(e) => e.key === "Enter" && commitSeconds()} />
      </label>
      {([["wake_sound", "Sound when a name is heard"], ["follow_up_sound", "Sound when the follow-up time ends"]] as const).map(
        ([key, label]) => (
          <label key={key} className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={talk[key]} onChange={(e) => save({ [key]: e.target.checked })} />
            {label}
          </label>
        ),
      )}
      <label className="flex flex-wrap items-center gap-3 text-sm">
        Quiet hours
        <input type="text" placeholder="23:00-07:00" className={`${FIELD} w-36`} value={hours} aria-label="Quiet hours"
          onChange={(e) => setHours(e.target.value)} onBlur={() => hours !== talk.quiet_hours && save({ quiet_hours: hours })} />
      </label>
      <p className="text-[11px] text-ink-dim">Empty is off. In quiet hours the wake word still works; nothing is said unasked, and softer.</p>
      <MicTest />
    </section>
  );
}

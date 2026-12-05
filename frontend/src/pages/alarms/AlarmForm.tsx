import { useState } from "react";
import { Form } from "../../components/Form";
import { BUTTON, FIELD } from "../../components/kit";
import { Card } from "../../components/ui";
import { change } from "../../lib/api";
import {
  CHANNELS, DAY_NAMES, DELIVERIES, SCHEDULES, draftOf, emptyDraft, payloadOf, problem, toggleDay,
} from "../../lib/alarms";
import type { AlarmDraft, AlarmView, ChannelId, DeliverId, ScheduleType } from "../../lib/alarms";

/** Create or edit one alarm. A mistake is shown under the form and nothing typed is lost. */
export function AlarmForm({ zone, existing, done, cancel }: {
  zone: string; existing?: AlarmView; done: (message: string) => void; cancel: () => void;
}) {
  const [draft, setDraft] = useState<AlarmDraft>(() => (existing ? draftOf(existing) : emptyDraft()));
  const set = <K extends keyof AlarmDraft>(name: K, value: AlarmDraft[K]) => setDraft((d) => ({ ...d, [name]: value }));

  const submit = async () => {
    const wrong = problem(draft, zone);
    if (wrong) return { ok: false, message: wrong, body: {} };
    return change("POST", existing ? `/api/alarms/${encodeURIComponent(existing.key)}` : "/api/alarms", payloadOf(draft));
  };

  return (
    <Card title={existing ? `Edit: ${existing.title}` : "New alarm"} aside={<button className={BUTTON} onClick={cancel}>Close</button>}>
      <Form label={existing ? "Save alarm" : "Add alarm"} submit={submit} onDone={done}>
        <div className="grid w-full gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <label className="text-xs text-ink-dim sm:col-span-2">
            Title
            <input className={`${FIELD} mt-1 w-full`} value={draft.title} onChange={(e) => set("title", e.target.value)} placeholder="Review the GHUMR campaign" />
          </label>
          <label className="text-xs text-ink-dim sm:col-span-2">
            Message (optional)
            <input className={`${FIELD} mt-1 w-full`} value={draft.body} onChange={(e) => set("body", e.target.value)} placeholder="What to say when it goes off" />
          </label>
          <label className="text-xs text-ink-dim">
            Repeats
            <select className={`${FIELD} mt-1 w-full`} value={draft.schedule} onChange={(e) => set("schedule", e.target.value as ScheduleType)}>
              {SCHEDULES.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
            </select>
          </label>
          <label className="text-xs text-ink-dim">
            Time ({zone})
            <input className={`${FIELD} mt-1 w-full`} type="time" value={draft.time} onChange={(e) => set("time", e.target.value)} />
          </label>
          {draft.schedule === "once" && (
            <label className="text-xs text-ink-dim">
              Date
              <input className={`${FIELD} mt-1 w-full`} type="date" value={draft.date} onChange={(e) => set("date", e.target.value)} />
            </label>
          )}
          {draft.schedule === "monthly" && (
            <label className="text-xs text-ink-dim">
              Day of the month
              <input className={`${FIELD} mt-1 w-full`} type="number" min={1} max={31} value={draft.month_day} onChange={(e) => set("month_day", e.target.value)} />
              <span className="mt-1 block">A day the month lacks falls on its last day.</span>
            </label>
          )}
          {draft.schedule === "weekly" && (
            <fieldset className="text-xs text-ink-dim sm:col-span-2">
              <legend>Day of the week</legend>
              <div className="mt-1 flex flex-wrap gap-1.5">
                {DAY_NAMES.map((name, i) => (
                  <label key={name} className={`cursor-pointer rounded-lg border px-2.5 py-1.5 text-sm ${draft.days.includes(i) ? "border-cyan/60 bg-cyan/15 text-cyan" : "border-white/10 text-ink-dim"}`}>
                    <input type="checkbox" className="sr-only" checked={draft.days.includes(i)} onChange={() => set("days", toggleDay(draft.days, i))} />
                    {name}
                  </label>
                ))}
              </div>
            </fieldset>
          )}
          <label className="text-xs text-ink-dim">
            Reaches me by
            <select className={`${FIELD} mt-1 w-full`} value={draft.channel} onChange={(e) => set("channel", e.target.value as ChannelId)}>
              {CHANNELS.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
            </select>
          </label>
          {draft.channel.startsWith("telegram") && (
            <label className="text-xs text-ink-dim">
              Said as
              <select className={`${FIELD} mt-1 w-full`} value={draft.deliver} onChange={(e) => set("deliver", e.target.value as DeliverId)}>
                {DELIVERIES.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
              </select>
            </label>
          )}
          <label className="text-xs text-ink-dim">
            Kind
            <select className={`${FIELD} mt-1 w-full`} value={draft.kind} onChange={(e) => set("kind", e.target.value as AlarmDraft["kind"])}>
              <option value="alarm">Alarm</option>
              <option value="briefing">Briefing</option>
            </select>
          </label>
          <label className="flex items-center gap-2 text-sm sm:col-span-2">
            <input type="checkbox" checked={draft.critical} onChange={(e) => set("critical", e.target.checked)} />
            Critical: keep going until I answer
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={draft.enabled} onChange={(e) => set("enabled", e.target.checked)} />
            Enabled
          </label>
        </div>
      </Form>
    </Card>
  );
}

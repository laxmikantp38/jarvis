import { useState } from "react";
import { Form } from "../../components/Form";
import { BUTTON, FIELD } from "../../components/kit";
import { Card } from "../../components/ui";
import { change } from "../../lib/api";
import { DAY_NAMES, SCHEDULES, toggleDay } from "../../lib/alarms";
import type { ScheduleType } from "../../lib/alarms";
import { NOTIFY_LABEL, automationDraftOf, automationPayload, emptyAutomation } from "../../lib/automations";
import type { AutomationDraft, AutomationView, AutomationsDoc, NotifyId } from "../../lib/automations";

/** Create or edit one automation. The server checks the employee may work in the workspace. */
export function AutomationForm({ doc, existing, done, cancel }: {
  doc: AutomationsDoc; existing?: AutomationView; done: (message: string) => void; cancel: () => void;
}) {
  const [draft, setDraft] = useState<AutomationDraft>(() => (existing ? automationDraftOf(existing) : emptyAutomation()));
  const set = <K extends keyof AutomationDraft>(name: K, value: AutomationDraft[K]) => setDraft((d) => ({ ...d, [name]: value }));
  const members = doc.members ?? [];
  const who = members.find((m) => m.key === draft.member);
  const spaces = (doc.workspaces ?? []).filter((w) => !who || who.workspaces.includes("*") || who.workspaces.includes(w.key));
  const zone = doc.zone ?? "";

  const submit = () =>
    change("POST", existing ? `/api/automations/${encodeURIComponent(existing.id)}` : "/api/automations", automationPayload(draft));

  return (
    <Card title={existing ? `Edit: ${existing.name}` : "New automation"} aside={<button className={BUTTON} onClick={cancel}>Close</button>}>
      <Form label={existing ? "Save automation" : "Add automation"} submit={submit} onDone={done}>
        <div className="grid w-full gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <label className="text-xs text-ink-dim sm:col-span-2">
            Name
            <input className={`${FIELD} mt-1 w-full`} value={draft.name} onChange={(e) => set("name", e.target.value)} placeholder="Plan the week's GHUMR posts" />
          </label>
          <label className="text-xs text-ink-dim">
            Employee
            <select className={`${FIELD} mt-1 w-full`} value={draft.member} onChange={(e) => set("member", e.target.value)}>
              {members.map((m) => <option key={m.key} value={m.key}>{m.name} ({m.title})</option>)}
            </select>
          </label>
          <label className="text-xs text-ink-dim">
            Workspace
            <select className={`${FIELD} mt-1 w-full`} value={draft.workspace} onChange={(e) => set("workspace", e.target.value)}>
              <option value="">No workspace</option>
              {spaces.map((w) => <option key={w.key} value={w.key}>{w.name}</option>)}
            </select>
          </label>
          <label className="text-xs text-ink-dim sm:col-span-2 xl:col-span-4">
            Instructions
            <textarea className={`${FIELD} mt-1 min-h-[88px] w-full`} value={draft.instructions} onChange={(e) => set("instructions", e.target.value)}
              placeholder="What the employee should do each time, written for them" />
          </label>
          <label className="text-xs text-ink-dim">
            Repeats
            <select className={`${FIELD} mt-1 w-full`} value={draft.schedule} onChange={(e) => set("schedule", e.target.value as ScheduleType)}>
              {SCHEDULES.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
            </select>
          </label>
          <label className="text-xs text-ink-dim">
            Time{zone ? ` (${zone})` : ""}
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
            </label>
          )}
          {draft.schedule === "weekly" && (
            <fieldset className="text-xs text-ink-dim sm:col-span-2">
              <legend>Days of the week</legend>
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
            Tell me
            <select className={`${FIELD} mt-1 w-full`} value={draft.notify} onChange={(e) => set("notify", e.target.value as NotifyId)}>
              {(Object.keys(NOTIFY_LABEL) as NotifyId[]).map((id) => <option key={id} value={id}>{NOTIFY_LABEL[id]}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2 text-sm sm:col-span-2">
            <input type="checkbox" checked={draft.catch_up} onChange={(e) => set("catch_up", e.target.checked)} />
            Catch up: run once when switched back on if it was skipped while off
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={draft.enabled} onChange={(e) => set("enabled", e.target.checked)} />
            Enabled
          </label>
        </div>
      </Form>
      <p className="mt-2 text-xs text-ink-dim">
        Each run is an ordinary job for the employee: their usual tools, approvals and budgets apply.
      </p>
    </Card>
  );
}

/** Alarms & Scheduler: the documents the server sends and the form's own rules. */

export type ScheduleType = "once" | "daily" | "weekdays" | "weekly" | "monthly";
export type ChannelId = "telegram" | "telegram-voice" | "in-app" | "beep";
export type DeliverId = "text" | "voice" | "call";

export interface AlarmView {
  key: string;
  title: string;
  body: string;
  kind: "alarm" | "briefing";
  channel: ChannelId;
  deliver?: DeliverId;
  critical: boolean;
  enabled: boolean;
  seeded: boolean;
  schedule: { type: ScheduleType; time: string; date: string; days: number[]; month_day: number | null };
  describe: string;
  next_due_at: string;
  next_local: string;
  last_fired_at: string;
  last_local: string;
  snooze_until: string;
  acknowledged_at: string;
  ringing: boolean;
  state: "ringing" | "snoozed" | "off" | "done" | "scheduled";
}

export interface AlarmsDoc {
  zone: string;
  now: string;
  snooze_minutes: number[];
  alarms: AlarmView[];
  ringing: string[];
}

export interface AlarmDraft {
  title: string;
  body: string;
  schedule: ScheduleType;
  time: string;
  date: string;
  days: number[];
  month_day: string;
  channel: ChannelId;
  deliver: DeliverId;
  critical: boolean;
  enabled: boolean;
  kind: "alarm" | "briefing";
}

export const SCHEDULES: readonly (readonly [ScheduleType, string])[] = [
  ["once", "One time"],
  ["daily", "Every day"],
  ["weekdays", "Weekdays"],
  ["weekly", "Weekly"],
  ["monthly", "Monthly"],
];

export const CHANNELS: readonly (readonly [ChannelId, string])[] = [
  ["telegram", "Telegram"],
  ["telegram-voice", "Telegram + voice note"],
  ["in-app", "In-app"],
  ["beep", "Desktop beep"],
];

/** How a Telegram alarm is said; a call that cannot ring arrives as a voice note. */
export const DELIVERIES: readonly (readonly [DeliverId, string])[] = [
  ["text", "Text message"],
  ["voice", "Voice note"],
  ["call", "Telegram call"],
];

export const CHANNEL_LABEL: Record<string, string> = Object.fromEntries(CHANNELS);
export const DELIVER_LABEL: Record<string, string> = Object.fromEntries(DELIVERIES);
export const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as const;

/** Today's date and the time of day as they are in the alarm's own zone, both as sortable text. */
export function inZone(zone: string, at: Date = new Date()): { date: string; time: string } {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).formatToParts(at);
  const pick = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  return { date: `${pick("year")}-${pick("month")}-${pick("day")}`, time: `${pick("hour")}:${pick("minute")}` };
}

export function emptyDraft(): AlarmDraft {
  return {
    title: "", body: "", schedule: "once", time: "09:00", date: "", days: [0], month_day: "1",
    channel: "telegram", deliver: "text", critical: false, enabled: true, kind: "alarm",
  };
}

export function draftOf(a: AlarmView): AlarmDraft {
  return {
    title: a.title,
    body: a.body === a.title ? "" : a.body,
    schedule: a.schedule.type,
    time: a.schedule.time,
    date: a.schedule.date,
    days: a.schedule.days.length ? a.schedule.days : [0],
    month_day: String(a.schedule.month_day ?? 1),
    channel: a.channel,
    deliver: a.deliver ?? "text",
    critical: a.critical,
    enabled: a.enabled,
    kind: a.kind,
  };
}

/** What is wrong with the draft, as a sentence; empty when it can be sent. The server checks again. */
export function problem(d: AlarmDraft, zone: string, now: Date = new Date()): string {
  if (!d.title.trim()) return "Give the alarm a title.";
  if (!/^\d{2}:\d{2}$/.test(d.time)) return "Choose the time of day.";
  if (d.schedule === "once") {
    if (!d.date) return "Choose the date it should go off.";
    const here = inZone(zone, now);
    if (`${d.date} ${d.time}` <= `${here.date} ${here.time}`) return "That time has already passed. Choose a time ahead of now.";
  }
  if (d.schedule === "weekly" && !d.days.length) return "Choose at least one day of the week.";
  if (d.schedule === "monthly") {
    const day = Number(d.month_day);
    if (!Number.isInteger(day) || day < 1 || day > 31) return "The day of the month must be between 1 and 31.";
  }
  return "";
}

/** The body the server expects: only the fields that belong to the chosen schedule. */
export function payloadOf(d: AlarmDraft): Record<string, unknown> {
  const base = {
    title: d.title.trim(), body: d.body.trim(), schedule: d.schedule, time: d.time,
    channel: d.channel, deliver: d.deliver, critical: d.critical, enabled: d.enabled, kind: d.kind,
  };
  if (d.schedule === "once") return { ...base, date: d.date };
  if (d.schedule === "weekly") return { ...base, days: [...d.days].sort() };
  if (d.schedule === "monthly") return { ...base, month_day: Number(d.month_day) };
  return base;
}

export const toggleDay = (days: number[], day: number): number[] =>
  days.includes(day) ? days.filter((d) => d !== day) : [...days, day].sort();

export const STATE_TONE: Record<AlarmView["state"], string> = {
  ringing: "bad", snoozed: "warn", off: "dim", done: "dim", scheduled: "ok",
};
export const STATE_WORD: Record<AlarmView["state"], string> = {
  ringing: "ringing", snoozed: "snoozed", off: "off", done: "done", scheduled: "active",
};

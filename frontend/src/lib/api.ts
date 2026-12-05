import type { LiveEvent, Overview, TalkLine } from "./types";
import type { ActivityPage } from "./activityTypes";

export async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url, { headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error(`${url} answered ${response.status}`);
  return (await response.json()) as T;
}

export const fetchOverview = (project: string) =>
  getJson<Overview>(`/api/overview?project=${encodeURIComponent(project)}`);

/** One page of the stored conversation, oldest first. `cursor` is the `before` for the next page back. */
export interface ConversationPage {
  lines: TalkLine[];
  more: boolean;
  cursor: number;
}

export async function fetchConversation(member = "chief", before?: number, limit = 50): Promise<ConversationPage> {
  const back = before === undefined ? "" : `&before=${before}`;
  const body = await getJson<{ messages?: TalkLine[]; more?: boolean; cursor?: number }>(
    `/api/conversation?member=${encodeURIComponent(member)}&limit=${limit}${back}`,
  );
  return { lines: body.messages ?? [], more: body.more ?? false, cursor: body.cursor ?? 0 };
}

export async function fetchTalk(member = "chief"): Promise<TalkLine[]> {
  return (await fetchConversation(member)).lines;
}

/** Archive the thread: the next message starts a fresh context, older history stays viewable. */
export async function newConversation(member = "chief"): Promise<void> {
  const response = await fetch("/api/conversation/new", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ member }),
  });
  if (!response.ok) throw new Error(`A new conversation could not be started (${response.status}).`);
}

/** The event types the server can send, read once before subscribing. */
export async function fetchEventTypes(): Promise<string[]> {
  const body = await getJson<{ types: string[] }>("/api/events?limit=1");
  return body.types;
}

export async function sendTalk(text: string, member = "chief"): Promise<string> {
  const response = await fetch("/api/talk", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ member, text }),
  });
  if (!response.ok) throw new Error(`The assistant could not take that (${response.status}).`);
  return ((await response.json()) as { job: string }).job;
}

/** What the assistant answered to a command, and the job it started (empty when it answered at once). */
export interface CommandReply {
  lines: string[];
  job: string;
}

/** Free text through the assistant's intake: workspace inference, its questions and every command. */
export async function sendCommand(text: string, member = "chief"): Promise<CommandReply> {
  const response = await fetch("/api/command", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(member === "chief" ? { text } : { text, member }),
  });
  if (!response.ok) throw new Error(`The assistant could not take that (${response.status}).`);
  const body = (await response.json()) as Partial<CommandReply>;
  return { lines: body.lines ?? [], job: body.job ?? "" };
}

export type EventSourceFactory = (url: string) => EventSource;
export type Timer = (run: () => void, ms: number) => unknown;

export interface StreamOptions {
  onEvent: (event: LiveEvent) => void;
  onStatus: (connected: boolean) => void;
  onGap?: () => void;
  /** Event types to listen for (SSE delivers each by its own name). */
  types: string[];
  after?: number;
  makeSource?: EventSourceFactory;
  wait?: Timer;
  retryMs?: number;
}

/**
 * A live event stream that reconnects. The browser retries by itself while the
 * connection is merely interrupted; when it gives up (CLOSED) a new source is opened
 * from the last event seen, so nothing is missed and nothing is shown twice.
 */
export function openStream(options: StreamOptions): () => void {
  const make = options.makeSource ?? ((url) => new EventSource(url));
  const wait = options.wait ?? ((run, ms) => window.setTimeout(run, ms));
  let last = options.after ?? 0;
  let fresh = true; // the next event is the first after (re)connecting
  let stopped = false;
  let source: EventSource | null = null;

  const connect = () => {
    if (stopped) return;
    // Live only on the first connect: replaying the whole log would flood the page.
    fresh = true;
    source = make(last > 0 ? `/api/events/stream?after=${last}` : "/api/events/stream");
    source.onopen = () => options.onStatus(true);
    source.onmessage = (message) => deliver(message);
    source.onerror = () => {
      options.onStatus(false);
      if (source && source.readyState === 2) {
        source.close();
        wait(connect, options.retryMs ?? 3000);
      }
    };
    source.addEventListener("stream.gap", () => {
      last = 0; // what follows is healed from the log; accept it all
      options.onGap?.();
    });
    for (const type of options.types) source.addEventListener(type, (m) => deliver(m as MessageEvent));
  };

  const deliver = (message: MessageEvent) => {
    let event: LiveEvent;
    try {
      event = JSON.parse(String(message.data)) as LiveEvent;
    } catch {
      return;
    }
    if (typeof event.id !== "number") return;
    if (event.id === 0) {
      // A broadcast (the voice's state): live only, never logged, so it never moves the resume point.
      options.onEvent(event);
      return;
    }
    // Ids that restart (a reset log) must not be dropped for ever as "already seen".
    if (fresh && event.id < last) last = event.id - 1;
    fresh = false;
    if (event.id <= last) return;
    last = event.id;
    options.onStatus(true);
    options.onEvent(event);
  };

  connect();
  return () => {
    stopped = true;
    source?.close();
  };
}

/** What a change came back with: the message to show, and whether it was accepted. */
export interface Change {
  ok: boolean;
  message: string;
  body: Record<string, unknown>;
}

/**
 * POST or DELETE and report the result as data. A refusal (validation, expiry, 403) is an
 * ordinary outcome to show inline, so it never throws; only the message differs.
 */
export async function change(method: "POST" | "DELETE", url: string, payload?: unknown): Promise<Change> {
  try {
    const response = await fetch(url, {
      method,
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: payload === undefined ? undefined : JSON.stringify(payload),
    });
    let body: Record<string, unknown> = {};
    try {
      body = (await response.json()) as Record<string, unknown>;
    } catch {
      /* an empty or non-JSON body */
    }
    const accepted = response.ok && body.ok !== false;
    const said = typeof body.message === "string" ? body.message : typeof body.detail === "string" ? body.detail : "";
    return { ok: accepted, message: said || (accepted ? "Done." : `The change was refused (${response.status}).`), body };
  } catch {
    return { ok: false, message: "Could not reach the assistant. Try again.", body: {} };
  }
}

export const decideApproval = (id: string, verb: "approve" | "deny") =>
  change("POST", `/api/approvals/${encodeURIComponent(id)}/${verb}`);

/** Rate one reply good or poor; a poor one may say why (and a correction is kept as a rule). */
export const rateReply = (
  target: { message_id?: number; job_id?: string },
  rating: "good" | "poor",
  reason = "",
  correction = false,
) => change("POST", "/api/feedback", { ...target, rating, reason, correction });

/** The activity log's address for these filters; empty ones are left out. */
export function activityUrl(filters: Record<string, string>, before = ""): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) if (value.trim()) params.set(key, value.trim());
  if (before) params.set("before", before);
  const query = params.toString();
  return query ? `/api/activity?${query}` : "/api/activity";
}

export const fetchActivity = (filters: Record<string, string>, before = "") =>
  getJson<ActivityPage>(activityUrl(filters, before));

export const activityJobUrl = (id: string) => `/api/activity/job/${encodeURIComponent(id)}`;

/** The comparison of saved runs, by file name: a label may hold ":" or "/", so each is encoded. */
export const evalCompareUrl = (files: string[]) =>
  `/api/eval/compare?labels=${files.map(encodeURIComponent).join(",")}`;

/** How long a model picked in chat stays first. */
export const PICK_HOURS = 2;

/**
 * Put one model first for an employee for two hours, through the same `/model` command chat
 * uses; the saved list is never touched. The reply is what the assistant said about it.
 */
export async function pickModel(member: string, ref: string): Promise<string> {
  const reply = await sendCommand(`/model ${member} ${ref} for ${PICK_HOURS}h`);
  return reply.lines.join(" ");
}

/** Back to the saved list: the temporary model is cleared. */
export const clearPickedModel = (member: string) =>
  change("DELETE", `/api/ai/overrides/${encodeURIComponent(member)}`);

import { useCallback, useEffect, useRef, useState } from "react";
import { fetchTalk, sendCommand } from "../lib/api";
import { useThreads } from "../lib/talkLive";
import { OPEN_CHAT, TEAM, setTarget, useTarget } from "../lib/talkTarget";
import { useChrome } from "../app/chrome";
import { useChatView } from "./teamView";
import { artOf } from "../lib/office";
import { useResource } from "../lib/resource";
import type { TeamData } from "../lib/workTypes";
import { MemberPicker } from "./MemberPicker";
import { primeAudio, tapMic } from "../lib/audioTap";
import { setAnimations, useAnimationsPref } from "../lib/motion";
import { barLevels, activeAnalyser, beginInflight, endInflight, resetVoice, setListening as markListening, setSpeaking as markSpeaking, useVoicePhase } from "../lib/voiceState";
import { onFrame, useMotion } from "../lib/motion";
import { useLive } from "../lib/live";
import { typing } from "../lib/talking";
import { ChatLines, ConversationTools } from "./Conversation";
import { ChatOrb, PanelHeader, Typing } from "./ChatChrome";
import { ModelPicker } from "./ModelPicker";
import { TalkButton } from "./TalkButton";
import "../polish.css";
import type { TalkLine } from "../lib/types";
import type { Playback, Recognition, VoiceCommand } from "../lib/voice";
import {
  MAX_SPOKEN,
  STOP_SPEAKING,
  VOICE_COMMAND,
  fetchVoiceSetup,
  playAudio,
  readSpoken,
  recogniser,
  setVoiceLanguage,
  speakAudio,
  transcribeAudio,
  useVoiceLanguage,
  writeSpoken,
} from "../lib/voice";

const CHIPS = [
  { label: "Status", text: "Status" },
  { label: "Create Task", text: "Create a task: " },
  { label: "Generate Video", text: "Create a video: " },
  { label: "Today's Report", text: "Give me today's report" },
  { label: "Set Alarm", text: "Set an alarm: " },
];

/** A message shown before the server has it: tracked by its own id, then by its job. */
interface Pending {
  cid: number;
  text: string;
  job?: string;
  /** How many stored lines from the owner already had this text when it was sent. */
  seen: number;
}

/** Stored lines from the owner with exactly this text. */
function ownerCopies(lines: TalkLine[], text: string): number {
  return lines.filter((l) => l.speaker === "you" && l.text.trim() === text).length;
}

/** The optimistic copy goes once the server holds the message: by its job, or by a new stored copy of its text. */
function stillPending(m: Pending, found: TalkLine[]): boolean {
  if (m.job && found.some((l) => l.speaker === "you" && l.job === m.job)) return false;
  return ownerCopies(found, m.text) <= m.seen;
}

/** Speech errors that just mean "nothing was said" or "stopped on purpose". */
const QUIET_SPEECH_ERRORS = new Set(["no-speech", "aborted"]);

/** A recording is cut off after this long, so a forgotten microphone cannot run on. */
const MAX_RECORDING_MS = 60_000;

/** Replies to a hands-free command are read aloud (even with spoken replies off) for this long after it. */
const VOICE_REPLY_MS = 180_000;

/** The top of the page's footer, in this (perhaps scaled) page's own pixels. */
const FOOT_CSS = "calc(var(--foot, 0px) / var(--zoom, 1))";

type PanelSize = "normal" | "min" | "max";
const SIZE_KEY = "assistant.conversationSize";
const OPEN_KEY = "assistant.conversationOpen";

/** Open unless the owner closed it last time, so a refresh shows the conversation straight away. */
function readOpen(): boolean {
  try {
    return window.localStorage.getItem(OPEN_KEY) !== "0";
  } catch {
    return true;
  }
}

/** The size the owner last opened it at (normal or large); a page always starts minimised to the icon. */
function readBigSize(): PanelSize {
  try {
    return window.localStorage.getItem(SIZE_KEY) === "max" ? "max" : "normal";
  } catch {
    return "normal";
  }
}

const PANEL_CLASS: Record<PanelSize, string> = {
  normal: "max-h-[70vh] w-[min(440px,calc(100vw-1.5rem))]",
  min: "w-[min(440px,calc(100vw-1.5rem))]",
  max: "max-h-[85vh] h-[85vh] w-[min(70vw,calc(100vw-1.5rem))]",
};

/** In the app window the page never opens a microphone: the service's own voice listens. */
const inAppWindow = () => typeof window !== "undefined" && "pywebview" in window;

const canRecord = () =>
  typeof navigator !== "undefined" && Boolean(navigator.mediaDevices?.getUserMedia) && typeof MediaRecorder !== "undefined";

export function CommandBar() {
  const { lastEvent, refresh, overview } = useLive();
  const name = overview?.name ?? "";
  const member = useTarget();
  const team = useResource<TeamData>("/api/team", null, 120_000);
  const people = (team.data?.members ?? []).map((m) => ({ ...m, photo: m.photo || artOf("team", m.key) }));
  const { threads, reread } = useThreads();
  const [text, setText] = useState("");
  const [open, setOpenState] = useState<boolean>(readOpen);
  const setOpen = useCallback((next: boolean | ((was: boolean) => boolean)) => {
    setOpenState((was) => {
      const value = typeof next === "function" ? next(was) : next;
      try {
        window.localStorage.setItem(OPEN_KEY, value ? "1" : "0");
      } catch {
        /* remembered for this visit only */
      }
      return value;
    });
  }, []);
  const scroller = useRef<HTMLDivElement | null>(null);
  /** True while the owner is reading near the bottom; scrolled up to read older lines, it stays put. */
  const pinned = useRef(true);
  const [menu, setMenu] = useState(false);
  const [lines, setLines] = useState<TalkLine[]>([]);
  /** The stored lines as last loaded, for counting copies when a message is sent. */
  const linesNow = useRef<TalkLine[]>([]);
  linesNow.current = lines;
  /** True once the conversation has been read at least once, so what was already there is not read aloud. */
  const [size, setSize] = useState<PanelSize>("min");
  const [unreadCount, setUnreadCount] = useState(0);
  const { setUnread } = useChrome();
  useEffect(() => setUnread(unreadCount), [setUnread, unreadCount]); // the footer's chat button shows it
  const replyCount = useRef(0);
  const [linesReady, setLinesReady] = useState(false);
  const [pending, setPending] = useState<Pending[]>([]);
  /** Messages the assistant answered on the spot (no job to read back): kept for this visit only. */
  const [answered, setAnswered] = useState<{ id: number; speaker: "you" | "assistant"; text: string }[]>([]);
  const [error, setError] = useState("");
  const [failed, setFailed] = useState("");
  const language = useVoiceLanguage();
  const setLanguage = setVoiceLanguage;
  const [listening, setListening] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [spoken, setSpoken] = useState<boolean>(() => readSpoken() ?? false);
  /** Each member's own voice id (from the server); the Chief of Staff and anyone missing use the saved voice. */
  const voices = useRef<Record<string, string>>({});
  /** Until when replies are read aloud because the owner spoke the command hands-free. */
  const voiceReplies = useRef(0);
  const voiceText = useRef("");
  /** A hands-free command waiting for its member's thread to be the open one. */
  const queued = useRef<VoiceCommand | null>(null);
  const memberNow = useRef(member);
  memberNow.current = member;
  const recorder = useRef<MediaRecorder | null>(null);
  const heard = useRef<Set<string>>(new Set());
  const sawLines = useRef(false);
  const playing = useRef<Promise<void>>(Promise.resolve());
  const clip = useRef<Playback | null>(null);
  const epoch = useRef(0);
  const starting = useRef(false);
  const stream = useRef<MediaStream | null>(null);
  const listener = useRef<Recognition | null>(null);
  const counter = useRef(0);
  const Speech = recogniser();
  const animations = useAnimationsPref();
  const phase = useVoicePhase();

  const load = useCallback(async () => {
    try {
      const found = await fetchTalk(member);
      setLines(found);
      setLinesReady(true);
      // What the server now holds replaces what was only shown optimistically.
      setPending((p) => p.filter((m) => stillPending(m, found)));
      // Quick answers are stored in the thread too now; once the server has them, drop the local copy.
      setAnswered((a) => a.filter((m) => !found.some((l) => l.text === m.text)));
    } catch {
      /* the next event or the open panel tries again */
    }
  }, [member]);

  // The stored conversation is there as soon as the page opens, and again for whoever is picked.
  useEffect(() => {
    setLines([]);
    setPending([]);
    setAnswered([]);
    setLinesReady(false);
    sawLines.current = false;
    void load();
  }, [load]);

  // The "Message" buttons on other pages open this panel with their member picked.
  useEffect(() => {
    const show = () => {
      setOpen(true);
      setSize(readBigSize());
      setUnreadCount(0);
    };
    window.addEventListener(OPEN_CHAT, show);
    return () => window.removeEventListener(OPEN_CHAT, show);
  }, [setOpen]);

  // What is on screen counts as read; in the team chat every member's thread is on screen.
  const watching = open && size !== "min";
  const view = useChatView({ member, people, cards: overview?.team, threads, watching, name });

  // New lines scroll into view while the owner is at the bottom; their own message always does.
  const toBottom = useCallback(() => {
    const box = scroller.current;
    if (box) box.scrollTop = box.scrollHeight;
  }, []);
  useEffect(() => {
    if (pinned.current) window.requestAnimationFrame(toBottom);
  }, [lines, answered, pending, toBottom]);
  useEffect(() => {
    if (!open || size === "min") return;
    pinned.current = true;
    window.requestAnimationFrame(toBottom);
  }, [open, size, toBottom]);

  // Refresh the conversation when it is on screen, once per burst of events.
  useEffect(() => {
    if (!open) return;
    const later = window.setTimeout(() => void load(), 300);
    return () => window.clearTimeout(later);
  }, [load, lastEvent, open]);

  // The server's own default, only until the owner has chosen in this browser; and each member's voice.
  useEffect(() => {
    void fetchVoiceSetup()
      .then((s) => {
        voices.current = s.members;
        if (readSpoken() === null) setSpoken(s.profile.spoken_replies);
      })
      .catch(() => undefined);
  }, []);

  // Read the assistant's new replies aloud, one after another; what was already there is never read back.
  useEffect(() => {
    const replies = [
      ...lines.filter((l) => l.speaker !== "you").map((l) => ({ key: `t|${l.at}|${l.text}`, text: l.text, who: l.speaker })),
      ...answered.filter((m) => m.speaker === "assistant").map((m) => ({ key: `a|${m.id}`, text: m.text, who: "chief" })),
    ];
    const before = heard.current;
    heard.current = new Set(replies.map((r) => r.key));
    const priming = linesReady && !sawLines.current;
    if (linesReady) sawLines.current = true;
    const forced = Date.now() < voiceReplies.current;
    if (!spoken && !forced) return;
    // In the team chat each reply is read in its own member's voice.
    const voiceOf = (who: string) => voices.current[memberNow.current === TEAM ? who : memberNow.current] ?? "";
    // A thread opened for a hands-free command may arrive with its reply already in it: that reply is new.
    const asked = forced ? lines.map((l) => l.speaker === "you" && l.text.trim() === voiceText.current).lastIndexOf(true) : -1;
    const answer = new Set(asked < 0 ? [] : lines.slice(asked + 1).filter((l) => l.speaker !== "you").map((l) => `t|${l.at}|${l.text}`));
    const fresh = replies.filter((r) => !before.has(r.key) && !(priming && r.key.startsWith("t|") && !answer.has(r.key)));
    for (const reply of fresh) {
      const mine = epoch.current;
      const voice = voiceOf(reply.who);
      playing.current = playing.current.then(async () => {
        try {
          const audio = await speakAudio(voice ? { text: reply.text.slice(0, MAX_SPOKEN), voice } : { text: reply.text.slice(0, MAX_SPOKEN) });
          if (mine !== epoch.current) return; // turned off while it was being made
          clip.current = playAudio(audio);
          markSpeaking(true);
          await clip.current.finished;
        } catch (failure) {
          setError(failure instanceof Error ? failure.message : "The reply could not be spoken.");
        } finally {
          markSpeaking(false);
        }
      });
    }
  }, [lines, answered, spoken, linesReady]);

  const resize = (next: PanelSize) => {
    setSize(next);
    if (next !== "min") setUnreadCount(0);
    if (next === "min") return; // only the open size is remembered; every visit starts at the icon
    try {
      window.localStorage.setItem(SIZE_KEY, next);
    } catch {
      /* the size lasts for this visit only */
    }
  };

  // A reply that arrives while the panel is minimised leaves a dot; it never expands the panel.
  useEffect(() => {
    const count = lines.filter((l) => l.speaker !== "you").length + answered.filter((m) => m.speaker === "assistant").length;
    if (size === "min" && linesReady && count > replyCount.current) setUnreadCount((n) => n + count - replyCount.current);
    replyCount.current = count;
  }, [lines, answered, size, linesReady]);

  // Stops the clip that is playing and drops everything queued behind it.
  const hush = useCallback(() => {
    epoch.current += 1;
    clip.current?.stop();
    clip.current = null;
    playing.current = Promise.resolve();
  }, []);

  // Turning replies off silences them.
  useEffect(() => {
    if (!spoken) hush();
  }, [spoken, hush]);

  // Hands-free "stop" / "bas" / "ruko".
  useEffect(() => {
    const stop = () => {
      voiceReplies.current = 0;
      hush();
    };
    window.addEventListener(STOP_SPEAKING, stop);
    return () => window.removeEventListener(STOP_SPEAKING, stop);
  }, [hush]);

  // Leaving the page releases the microphone and silences any clip.
  useEffect(
    () => () => {
      epoch.current += 1;
      clip.current?.stop();
      stream.current?.getTracks().forEach((t) => t.stop());
      resetVoice();
    },
    [],
  );

  const send = useCallback(
    async (raw: string, spokenHandsFree = false) => {
      const message = raw.trim();
      if (!message) return;
      voiceReplies.current = spokenHandsFree ? Date.now() + VOICE_REPLY_MS : 0;
      voiceText.current = spokenHandsFree ? message : "";
      const cid = ++counter.current;
      primeAudio();
      setError("");
      setFailed("");
      setText("");
      setOpen(true);
      setSize((s) => (s === "min" ? readBigSize() : s));
      pinned.current = true; // the owner's own message always comes into view
      setPending((p) => [...p, { cid, text: message, seen: ownerCopies(linesNow.current, message) }]);
      beginInflight();
      try {
        const reply = await sendCommand(message, member);
        if (reply.job) {
          setPending((p) => p.map((m) => (m.cid === cid ? { ...m, job: reply.job } : m)));
        } else {
          // Answered at once (a command, or a question back): no job will carry it into the thread.
          setPending((p) => p.filter((m) => m.cid !== cid));
          setAnswered((a) => [
            ...a,
            { id: cid * 100, speaker: "you", text: message },
            ...reply.lines.map((text, i) => ({ id: cid * 100 + i + 1, speaker: "assistant" as const, text })),
          ]);
        }
        await load();
        reread();
        refresh();
      } catch (failure) {
        setPending((p) => p.filter((m) => m.cid !== cid)); // only this one, not its twins
        setFailed(message);
        setError(failure instanceof Error ? failure.message : "That did not go through.");
      } finally {
        endInflight();
      }
    },
    [load, refresh, reread, member, setOpen],
  );
  const sendNow = useRef(send);
  sendNow.current = send;

  // A hands-free command: open its member's thread, then send it there as if typed, its reply read aloud.
  useEffect(() => {
    const heard = (event: Event) => {
      const said = (event as CustomEvent<VoiceCommand>).detail;
      if (!said?.text?.trim()) return;
      if (said.member === memberNow.current) {
        void sendNow.current(said.text, true);
        return;
      }
      queued.current = said;
      setTarget(said.member);
    };
    window.addEventListener(VOICE_COMMAND, heard);
    return () => window.removeEventListener(VOICE_COMMAND, heard);
  }, []);
  // Declared after the thread reset above, so a switched thread is cleared first and the message then stays.
  useEffect(() => {
    const said = queued.current;
    if (!said || said.member !== member) return;
    queued.current = null;
    void send(said.text, true);
  }, [member, send]);

  const record = async () => {
    if (recorder.current) {
      recorder.current.stop();
      return;
    }
    if (starting.current) return; // a second click while the permission prompt is open
    primeAudio();
    starting.current = true;
    let opened: MediaStream;
    try {
      opened = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setError("Microphone access was blocked.");
      return;
    } finally {
      starting.current = false;
    }
    stream.current = opened;
    const untap = tapMic(opened);
    const parts: Blob[] = [];
    const rec = new MediaRecorder(opened);
    const cutoff = window.setTimeout(() => rec.state === "recording" && rec.stop(), MAX_RECORDING_MS);
    rec.ondataavailable = (e) => e.data.size > 0 && parts.push(e.data);
    rec.onstop = () => {
      window.clearTimeout(cutoff);
      untap();
      markListening(false);
      opened.getTracks().forEach((t) => t.stop());
      stream.current = null;
      recorder.current = null;
      setListening(false);
      setTranscribing(true);
      transcribeAudio(new Blob(parts, { type: rec.mimeType }), language)
        .then((said) => (said.trim() ? send(said) : setError("I could not make out that recording.")))
        .catch((failure) => setError(failure instanceof Error ? failure.message : "The recording could not be read."))
        .finally(() => setTranscribing(false));
    };
    recorder.current = rec;
    setError("");
    rec.start();
    setListening(true);
    markListening(true);
  };

  const listen = () => {
    if (canRecord()) {
      void record();
      return;
    }
    if (!Speech) return;
    if (listening) {
      listener.current?.stop();
      return;
    }
    const heard = new Speech();
    heard.lang = language || "en-IN"; // Web Speech has no auto mode
    heard.interimResults = true;
    heard.continuous = false;
    heard.onresult = (event) => {
      const parts = Array.from(event.results);
      const said = parts.map((r) => r[0].transcript).join(" ");
      setText(said);
      if (parts[parts.length - 1].isFinal) void send(said);
    };
    heard.onend = () => {
      setListening(false);
      markListening(false);
    };
    heard.onerror = (e) => {
      setListening(false);
      markListening(false);
      if (e.error && QUIET_SPEECH_ERRORS.has(e.error)) return;
      setError(e.error === "not-allowed" ? "Microphone access was blocked." : "The microphone could not be used.");
    };
    listener.current = heard;
    try {
      heard.start();
      setListening(true);
      markListening(true);
    } catch {
      setListening(false);
      markListening(false);
      setError("The microphone is busy; try again in a moment.");
    }
  };

  return (
    <>
      {(!open || size === "min") && (
        <ChatOrb
          count={unreadCount}
          onOpen={() => {
            setOpen(true);
            resize(readBigSize());
          }}
        />
      )}
      {open && size !== "min" && (
        <aside
          className={`chat-panel fixed right-3 z-30 flex ${PANEL_CLASS[size]} flex-col rounded-2xl backdrop-blur-md`}
          style={{ bottom: `calc(${FOOT_CSS} + 5.5rem)`, maxHeight: "calc((100vh - var(--head, 0px) - var(--foot, 0px)) / var(--zoom, 1) - 6.5rem)" }}
          aria-label="Conversation"
        >
          <PanelHeader
            who={view.picked}
            title={view.title}
            state={view.state}
            size={size}
            onSize={resize}
            extra={<ModelPicker member={member} zone={overview?.zone} />}
          />
          <MemberPicker members={view.choices} picked={member} unread={view.dots} onPick={setTarget} />
          <div
            ref={scroller}
            onScroll={(e) => {
              const box = e.currentTarget;
              pinned.current = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
            }}
            className="scroll flex-1 space-y-2 overflow-y-auto p-4"
          >
            <ConversationTools shown={lines.length} onReset={() => void load()} member={member} />
            {lines.length === 0 && pending.length === 0 && answered.length === 0 && <p className="text-sm text-ink-dim">Nothing said yet.</p>}
            <ChatLines key={member} lines={lines} onSend={(t) => void send(t)} speaker={view.picked} speakers={view.speakers} />
            {answered.map((m) => (
              <p
                key={`a${m.id}`}
                className={`chat-in max-w-[85%] whitespace-pre-wrap rounded-2xl px-3.5 py-2 text-sm ${m.speaker === "you" ? "bubble-you ml-auto rounded-br-md" : "bubble-them rounded-bl-md"}`}
              >
                {m.text}
              </p>
            ))}
            {pending.map((m) => (
              <p key={`p${m.cid}`} className="chat-in bubble-you ml-auto max-w-[85%] rounded-2xl rounded-br-md px-3.5 py-2 text-sm opacity-70">
                {m.text}
              </p>
            ))}
            {view.typing && <Typing name={view.typing} />}
          </div>
        </aside>
      )}
      <form
        className="pointer-events-none fixed inset-x-0 z-20 bg-gradient-to-t from-[#050e1c] via-[#050e1c]/90 to-transparent px-5 pb-3 pt-6"
        style={{ bottom: FOOT_CSS }}
        onSubmit={(e) => {
          e.preventDefault();
          void send(text);
        }}
      >
        {error && (
          <p role="alert" className="pointer-events-auto mx-auto mb-2 max-w-[980px] rounded-xl bg-bad/15 px-3 py-2 text-sm text-bad">
            {error}{" "}
            {failed && (
              <button type="button" className="underline" onClick={() => void send(failed)}>
                Retry
              </button>
            )}
          </p>
        )}
        <div className="pointer-events-auto mx-auto flex max-w-[980px] -translate-x-[15px] items-center gap-3">
          {inAppWindow() ? (
            <TalkButton member={member === TEAM ? "" : member} onError={setError} />
          ) : (
            <button
              type="button"
              onClick={listen}
              disabled={(!Speech && !canRecord()) || transcribing}
              title={transcribing ? "Reading your recording..." : Speech || canRecord() ? "Push to talk" : "Voice input is not supported in this browser"}
              aria-label="Push to talk"
              className={`relative grid h-[58px] w-[58px] shrink-0 place-items-center rounded-full border-2 text-cyan ${listening ? "animate-pulse border-bad bg-bad/20 text-bad shadow-[0_0_22px_rgba(255,77,94,0.6)]" : "border-cyan/70 bg-[#0b1a2e] shadow-[0_0_22px_rgba(0,191,255,0.45)]"} disabled:cursor-not-allowed disabled:opacity-40`}
            >
              <span className="mic-ring" data-live={listening || phase !== "idle" ? "1" : "0"} aria-hidden />
              <span className="mic-ring second" data-live={listening || phase !== "idle" ? "1" : "0"} aria-hidden />
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                <rect x="9" y="3" width="6" height="12" rx="3" fill="currentColor" fillOpacity=".35" />
                <path d="M5 11a7 7 0 0014 0M12 18v3" />
              </svg>
            </button>
          )}
          <div className="flex min-w-0 flex-1 items-center gap-3 rounded-full border border-cyan/50 bg-[#0b1a2e]/90 py-1.5 pl-6 pr-1.5 shadow-[0_0_24px_rgba(0,191,255,0.25),inset_0_0_18px_rgba(0,191,255,0.08)] focus-within:border-cyan">
            <input
              value={text}
              onChange={(e) => { setText(e.target.value); typing(); }}
              placeholder={view.placeholder}
              aria-label="Command"
              className="min-w-0 flex-1 bg-transparent py-2 text-[14px] text-ink outline-none placeholder:text-ink-dim"
            />
            <div className="relative shrink-0">
              <button
                type="button"
                onClick={() => setMenu((m) => !m)}
                aria-label="More options"
                aria-expanded={menu}
                className="grid h-9 w-9 place-items-center rounded-full text-ink-dim hover:bg-white/10 hover:text-ink"
              >
                <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden><circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19" cy="12" r="1.8" /></svg>
              </button>
              {menu && (
                <div role="menu" className="absolute bottom-12 right-0 z-40 w-72 rounded-2xl border border-cyan/30 bg-[#0b1a2e] p-3 shadow-[0_0_24px_rgba(0,191,255,0.25)]">
                  <p className="label mb-2">Quick commands</p>
                  <div className="mb-3 flex flex-wrap gap-1.5" aria-label="Quick commands">
                    {CHIPS.map((chip) => (
                      <button
                        type="button"
                        key={chip.label}
                        className="rounded-full border border-cyan/30 bg-cyan/5 px-3 py-1 text-xs font-medium hover:border-cyan hover:bg-cyan/15"
                        onClick={() => {
                          setMenu(false);
                          if (chip.text.endsWith(": ")) setText(chip.text);
                          else void send(chip.text);
                        }}
                      >
                        {chip.label}
                      </button>
                    ))}
                  </div>
                  <label className="mb-2 flex items-center justify-between gap-2 text-xs text-ink-dim">
                    Read replies aloud
                    <input
                      type="checkbox"
                      aria-label="Read replies aloud"
                      checked={spoken}
                      onChange={(e) => { setSpoken(e.target.checked); writeSpoken(e.target.checked); primeAudio(); }}
                    />
                  </label>
                  <label className="mb-2 flex items-center justify-between gap-2 text-xs text-ink-dim" title={animations.reducedBySystem ? "Your system asks for reduced motion" : undefined}>
                    Animations
                    <input
                      type="checkbox"
                      aria-label="Animations"
                      checked={animations.on && !animations.reducedBySystem}
                      disabled={animations.reducedBySystem}
                      onChange={(e) => setAnimations(e.target.checked)}
                    />
                  </label>
                  <label className="mb-2 flex items-center justify-between gap-2 text-xs text-ink-dim">
                    Voice language
                    <select
                      value={language}
                      onChange={(e) => setLanguage(e.target.value)}
                      aria-label="Voice language"
                      className="rounded-lg border border-white/10 bg-navy-800/70 px-2 py-1 text-xs text-ink"
                    >
                      <option value="">Auto / Hinglish</option>
                      <option value="en-IN">English</option>
                      <option value="hi-IN">हिन्दी</option>
                    </select>
                  </label>
                  <button type="button" onClick={() => { setOpen((o) => !o); setMenu(false); }} className="w-full rounded-lg border border-white/10 px-3 py-1.5 text-xs hover:border-cyan/60">
                    {open ? "Hide" : "Chat"}
                  </button>
                </div>
              )}
            </div>
            <Wave active={listening} />
            <button type="submit" aria-label="Send" title="Send" className="btn-glow grid h-11 w-11 shrink-0 place-items-center rounded-full hover:brightness-110">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                <path d="M4 12h14M13 6l6 6-6 6" />
              </svg>
            </button>
          </div>
        </div>
      </form>
    </>
  );
}

/**
 * The boards' waveform: still while idle. While the microphone records, or a reply is spoken, the bars follow
 * the real level of that audio (Web Audio analyser). With no analyser (speech-API fallback) they stay still.
 */
function Wave({ active }: { active: boolean }) {
  const heights = [8, 16, 24, 14, 28, 18, 10, 22, 12, 6];
  const motion = useMotion();
  const phase = useVoicePhase();
  const live = motion && (phase === "listening" || phase === "speaking");
  const bars = useRef<(SVGRectElement | null)[]>([]);
  useEffect(() => {
    const clear = () => bars.current.forEach((b) => b && (b.style.transform = ""));
    if (!live) {
      clear();
      return;
    }
    const smooth = heights.map(() => 0);
    const off = onFrame(() => {
      barLevels(activeAnalyser(), heights.length).forEach((v, i) => {
        smooth[i] = smooth[i] * 0.6 + v * 0.4;
        const el = bars.current[i];
        if (el) el.style.transform = `scaleY(${(0.2 + smooth[i] * 0.8).toFixed(3)})`;
      });
    });
    return () => {
      off();
      clear();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [live]);
  return (
    <svg width="64" height="32" viewBox="0 0 64 32" aria-hidden data-live={live ? "1" : "0"} className={`hidden shrink-0 text-cyan sm:block ${active && !motion ? "" : active && !live ? "" : "wave-idle"}`}>
      {heights.map((h, i) => (
        <rect key={i} ref={(el) => { bars.current[i] = el; }} className="wave-bar" x={i * 6.4 + 1} y={16 - h / 2} width="3" height={h} rx="1.5" fill="currentColor" style={{ animationDelay: `${i * 90}ms`, opacity: active || live ? 1 : 0.7 }} />
      ))}
    </svg>
  );
}

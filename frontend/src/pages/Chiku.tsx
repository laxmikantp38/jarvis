import { useEffect, useState } from "react";
import { Badge, Card, Empty } from "../components/ui";
import { PillTabs } from "../components/PillTabs";
import { stamp } from "../components/kit";
import { change } from "../lib/api";
import { useResource } from "../lib/resource";
import {
  STATUS_TONE, jobUrl, parseDetail, parseJobs, parseWaitingBriefs, parseMusic, parseStatus, reshuffleUrl,
  type ChikuJob, type ChikuJobDetail, type ChikuMusic, type ChikuStatus,
} from "../lib/chiku";

const POLL_MS = 5000;
const PAGE = 50;

/** Polls while the tab is visible; stops when hidden and refreshes the moment it is shown again. */
function useVisible(): boolean {
  const [visible, setVisible] = useState(typeof document === "undefined" || document.visibilityState !== "hidden");
  useEffect(() => {
    const on = () => setVisible(document.visibilityState !== "hidden");
    document.addEventListener("visibilitychange", on);
    return () => document.removeEventListener("visibilitychange", on);
  }, []);
  return visible;
}

function usePolled<T>(url: string) {
  const visible = useVisible();
  return useResource<T>(url, visible, visible ? POLL_MS : 0);
}

function Unavailable({ error }: { error: string }) {
  const gone = /404|Failed to fetch|NetworkError|network/i.test(error);
  return (
    <p role="status" className="text-sm text-warn">
      {gone ? "Chiku data is not available yet. The Chiku bridge may not be set up or running on this machine." : `Could not load: ${error}`}
    </p>
  );
}

function Pill({ ok, label, detail, tone }: { ok: boolean; label: string; detail: string; tone?: "ok" | "warn" | "bad" }) {
  const t = tone ?? (ok ? "ok" : "bad");
  const dot = t === "ok" ? "bg-ok" : t === "warn" ? "bg-warn" : "bg-bad";
  return (
    <span title={detail} data-testid={`pill-${label}`} data-tone={t}
      className="inline-flex items-center gap-2 rounded-full border border-cyan/30 bg-navy-900/60 px-3 py-1 text-xs font-semibold">
      <span className={`h-2 w-2 rounded-full ${dot}`} aria-hidden />
      {label}: {ok ? "running" : "not running"}
    </span>
  );
}

export function StatusHeader({ status, error }: { status: ChikuStatus | null; error: string }) {
  if (!status) return error ? <Unavailable error={error} /> : <p className="text-sm text-ink-dim">Checking status...</p>;
  const test = status.publishMode === "test";
  const live = status.publishMode === "live";
  return (
    <div className="space-y-2" data-testid="chiku-status">
      <div className="flex flex-wrap gap-2">
        <Pill ok={status.assistant} label="Assistant" detail={status.assistant ? "Assistant is running" : "Assistant is not running"} />
        <Pill ok={status.bridge.running} label="Bridge" detail={status.bridge.detail || status.bridge.url || "Chiku bridge"} />
        <Pill ok={status.tailscale.running} label="Tailscale Serve" detail={status.tailscale.detail || status.tailscale.url || "Tailscale Serve"} />
        <span title={status.telegram ? "Telegram bot is connected" : "Telegram bot is not connected: approval cards cannot be sent"}
          data-testid="pill-Telegram" data-tone={status.telegram ? "ok" : "bad"}
          className="inline-flex items-center gap-2 rounded-full border border-cyan/30 bg-navy-900/60 px-3 py-1 text-xs font-semibold">
          <span className={`h-2 w-2 rounded-full ${status.telegram ? "bg-ok" : "bg-bad"}`} aria-hidden />
          Telegram bot: {status.telegram ? "connected" : "not connected"}
        </span>
      </div>
      <p data-testid="publish-mode" data-mode={status.publishMode}
        className={`rounded-lg border px-3 py-2 text-sm font-bold ${live ? "border-warn/70 bg-warn/15 text-warn" : test ? "border-ok/50 bg-ok/10 text-ok" : "border-bad/50 bg-bad/10 text-bad"}`}>
        {test ? "TEST MODE: nothing publishes publicly" : live ? "LIVE MODE: approved reels publish to the real accounts" : "Publish mode unknown"}
      </p>
    </div>
  );
}

function money(n: number | null): string {
  return n === null ? "" : `Rs ${n.toLocaleString("en-IN")}`;
}

function JobRow({ job, onOpen }: { job: ChikuJob; onOpen: () => void }) {
  const links = Object.entries(job.urls);
  return (
    <li className="glass px-3 py-3" data-testid="job-row">
      <button type="button" onClick={onOpen} className="block w-full text-left" aria-label={`Open ${job.id}`}>
        <div className="flex flex-wrap items-center gap-2">
          <span className="min-w-0 flex-1 truncate font-mono text-xs text-ink-dim">{job.id}</span>
          <Badge tone={STATUS_TONE[job.status] ?? "dim"}>{job.status}</Badge>
          {job.mode && <Badge tone={job.mode === "live" ? "warn" : "dim"}>{job.mode}</Badge>}
        </div>
        <p className="mt-1 text-sm font-semibold">
          {job.productName || "(no product name)"} <span className="font-normal text-ink-dim">{money(job.price)}</span>
        </p>
        <p className="mt-0.5 text-xs text-ink-dim">
          {job.platforms.join(", ") || "no platforms"}
          {job.createdAt && ` | ${stamp(job.createdAt)}`}
          {` | Telegram approval: ${job.approvalState || "not sent"}`}
        </p>
        {job.brief && (
          <p className="mt-0.5 text-xs text-ink-dim" data-testid="brief-line">
            Brief {job.brief.briefId} | revision {job.brief.revision} | {job.brief.status}
            {job.brief.feedback && ` | Kabir: ${job.brief.feedback}`}
          </p>
        )}
      </button>
      {links.length > 0 && (
        <p className="mt-1 flex flex-wrap gap-x-3 text-xs">
          {links.map(([p, u]) => <a key={p} href={u} target="_blank" rel="noreferrer" className="text-cyan underline">{p}</a>)}
        </p>
      )}
      {job.error && <p className="mt-1 text-xs text-bad">Error: {job.error}</p>}
    </li>
  );
}

function CopyButton({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button" className="rounded-full border border-cyan/50 px-3 py-0.5 text-xs font-semibold text-cyan hover:bg-cyan/10"
      onClick={() => {
        void navigator.clipboard?.writeText(text).then(() => setDone(true), () => setDone(false));
      }}>
      {done ? "Copied" : "Copy"}
    </button>
  );
}

export function JobDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const { data, error, loading } = usePolled<unknown>(jobUrl(id));
  const d: ChikuJobDetail | null = data ? parseDetail(data) : null;
  return (
    <aside className="glass p-4" aria-label={`Details for ${id}`} data-testid="job-detail">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h3 className="font-display text-base font-bold">{d?.productName || id}</h3>
        <button type="button" onClick={onClose} className="text-sm text-ink-dim hover:text-ink">Close</button>
      </div>
      {loading && <p className="text-sm text-ink-dim">Loading...</p>}
      {error && !d && <Unavailable error={error} />}
      {d && (
        <div className="space-y-3 text-sm">
          <p className="font-mono text-xs text-ink-dim">{d.id} | {d.status}{d.mode ? ` | ${d.mode}` : ""}</p>
          {Boolean(d.productUrl) && <p>Product link: <a href={d.productUrl} target="_blank" rel="noreferrer" className="break-all text-cyan underline">{d.productUrl}</a></p>}
          {d.goesPublic.length > 0 ? (
            <div className="space-y-3" data-testid="goes-public">
              <p className="font-semibold">Goes public with your approval</p>
              {d.goesPublic.map((w) => (
                <div key={w.label}><p className="label">{w.label}</p><p className="whitespace-pre-wrap break-words">{w.text}</p></div>
              ))}
            </div>
          ) : (
            <>
              <div><p className="label">Instagram caption</p><p className="whitespace-pre-wrap">{d.captionInstagram || "none"}</p></div>
              <div><p className="label">Facebook caption</p><p className="whitespace-pre-wrap">{d.captionFacebook || "none"}</p></div>
            </>
          )}
          {d.finalVideo ? (
            <video controls preload="metadata" src={d.finalVideo} data-testid="final-preview" className="max-h-[420px] w-full rounded-lg bg-black" />
          ) : (
            <p className="text-ink-dim">No final reel yet.</p>
          )}
          <div data-testid="first-comments">
            <p className="label">First comment</p>
            {d.comments.length === 0 && <p className="whitespace-pre-wrap">{d.firstComment || "Not posted yet."}</p>}
            {d.comments.map((c) => (
              <div key={c.platform} className="mt-1 rounded-lg border border-white/10 p-2">
                <p className="text-xs font-semibold capitalize">{c.platform}{c.status ? ` (${c.status})` : ""}</p>
                <p className="whitespace-pre-wrap">{c.text}</p>
                {(c.pin === "manual_required" || d.pinComment === "manual_required") && (
                  <p className="mt-1 text-warn" data-testid="pin-note">Pin this comment manually in the app/Studio. It cannot be pinned through the official API.</p>
                )}
                <div className="mt-1"><CopyButton text={c.text} /></div>
              </div>
            ))}
            {d.comments.length === 0 && d.pinComment === "manual_required" && (
              <p className="mt-1 text-warn" data-testid="pin-note">Pin this comment manually in the app/Studio.</p>
            )}
            {d.comments.length === 0 && d.firstComment && <div className="mt-1"><CopyButton text={d.firstComment} /></div>}
          </div>
          <div>
            <p className="label">Stories</p>
            {d.stories.length === 0 ? <p className="text-ink-dim">No story status yet.</p> : (
              <ul>{d.stories.map((s) => <li key={s.platform} className="capitalize">{s.platform}: {s.status || "unknown"}{s.reason ? ` (${s.reason})` : ""}</li>)}</ul>
            )}
          </div>
          <details>
            <summary className="cursor-pointer text-cyan">result.json details</summary>
            <pre className="mt-1 max-h-72 overflow-auto rounded-lg bg-black/40 p-2 text-xs">{JSON.stringify(d.result ?? {}, null, 2)}</pre>
          </details>
        </div>
      )}
    </aside>
  );
}

function Jobs() {
  const { data, error, loading } = usePolled<unknown>("/api/chiku/jobs");
  const [open, setOpen] = useState("");
  const [shown, setShown] = useState(PAGE);
  const jobs = data ? parseJobs(data) : [];
  const waiting = data ? parseWaitingBriefs(data) : [];
  return (
    <Card title="Chiku / Muse Jobs" aside={<span className="text-xs text-ink-dim">refreshes every 5 s</span>}>
      {loading && !data && <p className="text-sm text-ink-dim">Loading jobs...</p>}
      {error && <Unavailable error={error} />}
      {Boolean(data) && jobs.length === 0 && waiting.length === 0 && <Empty>No Chiku jobs yet</Empty>}
      {waiting.length > 0 && (
        <ul className="mb-3 space-y-1 text-xs" data-testid="waiting-briefs">
          {waiting.map((b) => (
            <li key={b.jobId} className="glass px-3 py-2">
              <span className="font-mono text-ink-dim">{b.jobId}</span> {b.product} | revision {b.revision} | <Badge tone={b.status === "expired" ? "bad" : "cyan"}>{b.status === "open" ? "waiting for Chiku" : b.status}</Badge>
              {b.feedback && <span className="text-ink-dim"> | Kabir: {b.feedback}</span>}
            </li>
          ))}
        </ul>
      )}
      <div className="grid gap-4 lg:grid-cols-[1fr_minmax(0,1fr)]">
        <div>
          <ul className="space-y-2">
            {jobs.slice(0, shown).map((j) => <JobRow key={j.id} job={j} onOpen={() => setOpen(j.id)} />)}
          </ul>
          {jobs.length > shown && (
            <button type="button" onClick={() => setShown(shown + PAGE)} className="mt-2 rounded-full border border-cyan/50 px-3 py-1 text-xs font-semibold text-cyan">
              Show more ({jobs.length - shown} left)
            </button>
          )}
        </div>
        {open && <JobDetail id={open} onClose={() => setOpen("")} />}
      </div>
    </Card>
  );
}

function Reshuffle({ job }: { job: ChikuJob | undefined; }) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  if (!job) return <p className="text-xs text-ink-dim">Job not listed.</p>;
  const can = job.status === "awaiting_approval" && !busy;
  const run = async () => {
    if (!window.confirm("Pick a new song, make a new final reel and send a new approval card? Nothing is published.")) return;
    setBusy(true);
    const r = await change("POST", reshuffleUrl(job.id));
    setBusy(false);
    setMessage(r.ok ? r.message : `Could not reshuffle: ${r.message}`);
  };
  return (
    <div className="mt-2">
      <button type="button" disabled={!can} onClick={() => void run()}
        title={job.status === "awaiting_approval" ? "" : "Only possible while the job is awaiting approval"}
        className="rounded-full border border-cyan/50 px-3 py-1 text-xs font-semibold text-cyan enabled:hover:bg-cyan/10 disabled:cursor-not-allowed disabled:opacity-40">
        Reshuffle music
      </button>
      {message && <p role="status" className="mt-1 text-xs">{message}</p>}
    </div>
  );
}

function Music() {
  const music = usePolled<unknown>("/api/chiku/music");
  const jobsRes = usePolled<unknown>("/api/chiku/jobs");
  const m: ChikuMusic | null = music.data ? parseMusic(music.data) : null;
  const jobs = jobsRes.data ? parseJobs(jobsRes.data) : [];
  return (
    <Card title="Music" aside={<span className="text-xs text-ink-dim">local MP3 library</span>}>
      {music.loading && !m && <p className="text-sm text-ink-dim">Loading music...</p>}
      {music.error && <Unavailable error={music.error} />}
      {m && (
        <div className="space-y-4">
          <p className="text-sm">Folder: <span className="break-all font-mono text-xs">{m.folder || "not set"}</span> | <span data-testid="music-total">{m.total} songs</span></p>
          <div className="space-y-1">
            {m.groups.length === 0 && <Empty>No songs found in the music folder.</Empty>}
            {m.groups.map((g) => (
              <details key={g.name} className="glass px-3 py-2">
                <summary className="cursor-pointer text-sm font-semibold">{g.name} ({g.count})</summary>
                <ul className="mt-1 text-xs text-ink-dim">{g.tracks.map((t) => <li key={t}>{t}</li>)}</ul>
              </details>
            ))}
          </div>
          <div>
            <p className="label">Songs per job</p>
            {m.jobs.length === 0 && <Empty>No music chosen yet.</Empty>}
            <ul className="space-y-2">
              {m.jobs.map((j) => (
                <li key={j.jobId} className="glass px-3 py-3 text-sm" data-testid="music-job">
                  <p className="font-mono text-xs text-ink-dim">{j.jobId}</p>
                  <p>Chiku suggested: {[j.type, j.mood].filter(Boolean).join(" / ") || "nothing"}{j.keywords.length > 0 && ` (${j.keywords.join(", ")})`}</p>
                  <p>Chosen: <span className="font-semibold">{j.chosen || "none yet"}</span></p>
                  {j.why && <p className="text-xs text-ink-dim">Why: {j.why}</p>}
                  <Reshuffle job={jobs.find((x) => x.id === j.jobId)} />
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </Card>
  );
}

const TABS = [["jobs", "Chiku Jobs"], ["music", "Music"]] as const;

export function Chiku() {
  const status = usePolled<unknown>("/api/chiku/status");
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("jobs");
  return (
    <div className="space-y-4">
      <StatusHeader status={status.data ? parseStatus(status.data) : null} error={status.error} />
      <PillTabs label="Chiku sections" tabs={TABS} value={tab} onPick={setTab} />
      {tab === "jobs" ? <Jobs /> : <Music />}
    </div>
  );
}

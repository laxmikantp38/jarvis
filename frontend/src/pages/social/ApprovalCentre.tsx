import type { ReactNode } from "react";
import { Action } from "../../components/Action";
import { BUTTON_PRIMARY, stamp } from "../../components/kit";
import { Badge, Card, Empty } from "../../components/ui";
import { change } from "../../lib/api";
import type { ApprovalCentre as Centre, DecidedPost, MediaRef, PendingPost } from "../../lib/socialTypes";
import { PUBLICATION_TONE, PUBLICATION_WORD, TestBadge, TimePicker } from "./parts";

const OUTCOME_TONE: Record<string, string> = { granted: "ok", used: "ok", refused: "bad", expired: "warn" };
const OUTCOME_WORD: Record<string, string> = { granted: "approved", used: "approved and done", refused: "rejected", expired: "expired" };

const decide = (id: string, verb: string, payload?: unknown) =>
  change("POST", `/api/social/approvals/${encodeURIComponent(id)}/${verb}`, payload);

export function Media({ media, className = "h-56" }: { media: MediaRef; className?: string }) {
  if (!media.url) return <div className={`grid place-items-center rounded-xl bg-white/5 text-xs text-ink-dim ${className}`}>media missing</div>;
  const box = `w-full rounded-xl bg-[#050d18] object-contain ${className}`;
  return media.kind === "video"
    ? <video className={box} controls preload="metadata" src={media.url} aria-label={`Preview: ${media.title}`} />
    : <img className={box} src={media.url} alt={`Preview: ${media.title}`} loading="lazy" />;
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="text-sm">
      <p className="label">{label}</p>
      <div className="mt-0.5 whitespace-pre-wrap break-words">{children}</div>
    </div>
  );
}

function Qa({ qa }: { qa: PendingPost["qa"] }) {
  if (!qa) return <Badge tone="dim">QA not run</Badge>;
  return (
    <span className="flex flex-col gap-1">
      <Badge tone={qa.passed ? "ok" : "bad"}>{qa.passed ? "QA passed" : "QA failed"}</Badge>
      {qa.reasons.map((r, i) => <span key={i} className="text-xs text-warn">{r}</span>)}
    </span>
  );
}

function Pending({ item, zone, done }: { item: PendingPost; zone: string; done: (m: string) => void }) {
  const p = item.package;
  const failedQa = item.qa ? !item.qa.passed : false;
  const why = failedQa ? "QA failed: the manager must fix it first" : undefined;
  const test = item.test ? " (TEST: nothing will be posted for real)" : "";
  return (
    <li className="glass grid gap-4 p-4 lg:grid-cols-[18rem_minmax(0,1fr)]">
      <div className="space-y-2">
        <Media media={item.asset} className="h-72" />
        {!!item.asset.slides?.length && (
          <ul className="grid grid-cols-4 gap-2" aria-label="Carousel images">
            {item.asset.slides.map((url) => <li key={url}><img className="h-16 w-full rounded-lg object-cover" src={url} alt="" loading="lazy" /></li>)}
          </ul>
        )}
      </div>
      <div className="min-w-0 space-y-3">
        <p className="flex flex-wrap items-center gap-2">
          <TestBadge test={item.test} />
          <span className="font-display text-lg font-bold">{item.asset.title}</span>
          {item.version && <Badge tone="cyan">version {item.version}</Badge>}
          <Qa qa={item.qa} />
        </p>
        <div className="grid gap-3 md:grid-cols-2">
          <Field label="Instagram caption">{"ig_caption" in p ? p.ig_caption || "(none)" : "(none)"}</Field>
          <Field label="Facebook caption">{"fb_caption" in p ? p.fb_caption || "(none)" : "(none)"}</Field>
          {"also_public" in p && p.also_public?.map((w) => <Field key={w.label} label={w.label}>{w.text}</Field>)}
        </div>
        <div className="grid gap-3 md:grid-cols-3">
          {"campaign" in p && p.campaign && <Field label="Campaign">{p.campaign}</Field>}
          {"hashtags" in p && p.hashtags.length > 0 && <Field label="Hashtags">{p.hashtags.join(" ")}</Field>}
          {"cta" in p && p.cta && <Field label="Call to action">{p.cta}</Field>}
          {"link" in p && p.link && <Field label="Link"><a className="text-cyan underline" href={p.link} target="_blank" rel="noreferrer">{p.link}</a></Field>}
          <Field label="Asked for">{item.asked_platforms.join(", ") || "every connected platform"}</Field>
          <Field label="When">{item.scheduled}</Field>
        </div>
        <p className="text-xs text-ink-dim">
          {item.job ? `For ${item.job.member}'s job "${item.job.title}" · ` : ""}asked {stamp(item.requested_at, zone)} · {item.left_minutes} min left
        </p>
        <div className="flex flex-wrap items-start gap-2">
          <Action label="Approve both" className={BUTTON_PRIMARY} disabled={failedQa} why={why} confirm={`Publish to Instagram and Facebook${test}?`} run={() => decide(item.id, "approve")} done={done} />
          <Action label="Instagram only" disabled={failedQa} why={why} confirm={`Publish to Instagram only${test}?`} run={() => decide(item.id, "instagram")} done={done} />
          <Action label="Facebook only" disabled={failedQa} why={why} confirm={`Publish to Facebook only${test}?`} run={() => decide(item.id, "facebook")} done={done} />
          {!failedQa && <TimePicker label="Schedule" run={(at) => decide(item.id, "schedule", { at })} done={done} />}
          <Action label="Reject" confirm="Reject this version? It will never be published." run={() => decide(item.id, "reject")} done={done} />
        </div>
      </div>
    </li>
  );
}

function History({ rows, zone }: { rows: DecidedPost[]; zone: string }) {
  if (!rows.length) return <Empty>No post decisions yet.</Empty>;
  return (
    <ul className="divide-y divide-white/5">
      {rows.map((r) => (
        <li key={r.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-sm">
          <Badge tone={OUTCOME_TONE[r.outcome] ?? "dim"}>{OUTCOME_WORD[r.outcome] ?? r.outcome}</Badge>
          <span className="min-w-0 flex-1 truncate">{r.asset.title}{r.version ? ` · version ${r.version}` : ""}</span>
          {r.publications.map((p) => (
            <span key={p.id} className="inline-flex items-center gap-1">
              {p.test && <Badge tone="warn">TEST</Badge>}
              <Badge tone={PUBLICATION_TONE[p.status] ?? "dim"}>{p.platform}: {PUBLICATION_WORD[p.status] ?? p.status}</Badge>
            </span>
          ))}
          <span className="text-xs text-ink-dim">{r.decided_by ? `${r.decided_by} · ` : ""}{stamp(r.decided_at || r.requested_at, zone)}</span>
        </li>
      ))}
    </ul>
  );
}

/** Every post waiting on him, with what will go out where, and the same choices as on Telegram. */
export function ApprovalCentre({ data, zone, done }: { data: Centre; zone: string; done: (m: string) => void }) {
  return (
    <div className="space-y-4">
      {data.pending.length ? (
        <ul className="space-y-3" aria-label="Posts waiting for approval">
          {data.pending.map((item) => <Pending key={item.id} item={item} zone={zone} done={done} />)}
        </ul>
      ) : (
        <Card accent="#00BFFF" title="Waiting on you"><Empty>No post is waiting for your approval.</Empty></Card>
      )}
      <Card accent="#00BFFF" title="Past post decisions" aside={<span className="text-xs text-ink-dim">approved, rejected and expired</span>}>
        <History rows={data.history} zone={zone} />
      </Card>
    </div>
  );
}

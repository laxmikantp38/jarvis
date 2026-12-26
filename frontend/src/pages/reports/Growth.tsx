import { useState } from "react";
import { Face } from "../../components/Face";
import { Badge, Card, Empty, StatusChip } from "../../components/ui";
import { change } from "../../lib/api";
import { useResource } from "../../lib/resource";
import type { GrowthDoc, GrowthReels, GrowthRec, GrowthMerchant, GrowthReport, GrowthSearchRow, GrowthWeb } from "../../lib/growth";

/** Kabir's growth read of ghumr.in: the latest reports, every recommendation with its evidence, and the budget. */

function Metric({ label, value }: { label: string; value: string | undefined }) {
  return (
    <div className="glass min-w-0 px-3 py-3 text-center">
      <p className="font-display text-[22px] font-extrabold leading-none">{value ?? "not available"}</p>
      <p className="mt-1.5 text-[12px] text-ink-dim">{label}</p>
    </div>
  );
}

const PLAN_WORDS: Record<GrowthReels["plan"], string> = {
  not_needed: "no plan approval asked",
  not_proposed: "not proposed",
  waiting: "waiting on you",
  approved: "approved",
  refused: "refused",
  lapsed: "not answered in time",
};

/** One line: the day's reel target against what was made, sent for approval and published. */
export function ReelsLine({ reels }: { reels: GrowthReels }) {
  return (
    <p className="glass rounded-lg px-3 py-2 text-sm" data-testid="todays-reels">
      <span className="font-semibold">Today's reels:</span> target {reels.target}, made {reels.made}, sent for
      approval {reels.sent}, published {reels.published}. <span className="text-ink-dim">Plan: {PLAN_WORDS[reels.plan] ?? reels.plan}.</span>
    </p>
  );
}

function Report({ report, title }: { report: GrowthReport | null; title: string }) {
  if (!report) return <Card title={title}><Empty>No report yet. The first one arrives at the next scheduled time.</Empty></Card>;
  const m = report.metrics;
  const span = report.period.from === report.period.to ? report.period.from : `${report.period.from} to ${report.period.to}`;
  return (
    <Card title={title} aside={<span className="text-xs text-ink-dim">{span}</span>}>
      {!report.available ? (
        <p role="status" className="text-sm text-warn">Data unavailable: {report.reason}. No number is shown because none could be read.</p>
      ) : (
        <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Metric label="Revenue (tests excluded)" value={m.revenue} />
            <Metric label="Orders counted" value={m["orders.counted"]} />
            <Metric label="Checkout to paid" value={m["funnel.placed_pct"]} />
            <Metric label="Out of stock (published)" value={m["products.unavailable_pct"]} />
          </div>
          {report.margin && (
            <p className="text-sm">
              Contribution margin {report.margin.contribution} ({report.margin.contribution_pct}){" "}
              <Badge tone={report.margin.contribution_basis === "actual" ? "ok" : "warn"}>{report.margin.contribution_basis}</Badge>
            </p>
          )}
          <WebBlock web={report.web ?? null} />
          {report.merchant && <ShoppingBlock m={report.merchant} />}
          {report.products && (
            <div className="grid gap-3 sm:grid-cols-2">
              <ProductList title="Top products" rows={report.products.top} />
              <ProductList title="Lowest sellers that sold" rows={report.products.bottom} />
            </div>
          )}
        </div>
      )}
      {report.cautions.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm text-warn">{report.cautions.map((c, i) => <li key={i}>{c}</li>)}</ul>
      )}
      {report.gaps.length > 0 && (
        <details className="mt-3 text-xs text-ink-dim">
          <summary>Missing or not stored ({report.gaps.length})</summary>
          <ul className="mt-1 space-y-1">{report.gaps.map((g, i) => <li key={i}>{g}</li>)}</ul>
        </details>
      )}
    </Card>
  );
}

function SearchList({ title, rows }: { title: string; rows: GrowthSearchRow[] }) {
  return (
    <div>
      <p className="mb-1 text-[13px] font-semibold">{title}</p>
      {rows.length ? (
        <ul className="space-y-1 text-sm">
          {rows.map((r, i) => <li key={i} className="break-words">{r.key}: {r.clicks} clicks, {r.impressions} impressions, CTR {r.ctr}, position {r.position}</li>)}
        </ul>
      ) : (
        <p className="text-sm text-ink-dim">None.</p>
      )}
    </div>
  );
}

/** Traffic, estimated conversion, funnel and search from GA4 and Search Console (read-only). */
function WebBlock({ web }: { web: GrowthWeb | null }) {
  if (!web || !web.connected) {
    return <p className="text-xs text-ink-dim">Traffic and search are not connected: no Google Analytics or Search Console data, so no visit-to-order rate is shown.</p>;
  }
  return (
    <div className="space-y-3 border-t border-white/10 pt-3">
      {web.ga4_ok && (
        <div className="space-y-2">
          <p className="text-[13px] font-semibold">Traffic, last 28 days <span className="font-normal text-ink-dim">({web.ga4_period}, consented visitors only)</span></p>
          <p className="text-sm">
            {web.sessions ?? "not available"} sessions. Visit-to-order {web.conversion.pct ?? "not available"}{" "}
            <Badge tone="warn">estimated</Badge>
            {web.conversion.thin && <span className="text-warn"> too thin to judge ({web.conversion.orders ?? "?"} orders)</span>}
          </p>
          <ul className="space-y-1 text-sm">{web.channels.map((c, i) => <li key={i}>{c.source_medium}: {c.sessions} sessions ({c.share})</li>)}</ul>
          {web.funnel.length > 0 && (
            <p className="text-sm">
              {web.funnel.map((s) => `${s.label} ${s.count}${s.drop ? ` (-${s.drop})` : ""}`).join(" > ")}
            </p>
          )}
        </div>
      )}
      {web.search_ok && (
        <div className="grid gap-3 sm:grid-cols-2">
          <SearchList title="Top search queries" rows={web.queries} />
          <SearchList title="Top pages in search" rows={web.pages} />
          <SearchList title="Seen often, rarely clicked" rows={web.low_ctr_pages} />
          <SearchList title="Ranking 8-20: SEO opportunities" rows={web.opportunities} />
        </div>
      )}
      {web.cautions.map((c, i) => <p key={i} className="text-sm text-warn">{c}</p>)}
      {web.data_quality && <p className="text-xs text-ink-dim">{web.data_quality}</p>}
    </div>
  );
}

/** The Google Merchant Center feed behind Shopping (read-only; weekly report only). */
function ShoppingBlock({ m }: { m: GrowthMerchant }) {
  if (!m.ok) return <p className="text-xs text-ink-dim">Google Shopping: {m.note}</p>;
  return (
    <div className="space-y-2 border-t border-white/10 pt-3">
      <p className="text-[13px] font-semibold">Google Shopping <span className="font-normal text-ink-dim">(the feed Google holds, not the shop)</span></p>
      <p className="text-sm">
        {m.products ?? "not available"} products in the feed
        {m.shop_published != null && `; the shop says ${m.shop_published} are published (${m.vs_published} difference)`}
        {m.complete === false && " (partial)"}
      </p>
      <ul className="space-y-1 text-sm">
        {(m.destinations ?? []).map((d) => <li key={d.key}>{d.label}: {d.approved} approved, {d.pending} pending, {d.disapproved} disapproved</li>)}
      </ul>
      {(m.issues ?? []).slice(0, 5).map((i) => (
        <p key={i.code + i.severity} className="break-words text-sm">{i.description} [{i.severity}]: {i.count} products (e.g. {i.examples.slice(0, 3).join(", ")})</p>
      ))}
      <p className="text-sm">
        {m.performance
          ? `Performance ${m.performance.period}: ${m.performance.impressions} impressions, ${m.performance.clicks} clicks, CTR ${m.performance.ctr ?? "not available"}`
          : `Performance: ${m.performance_note || "not available"}`}
      </p>
      {(m.cautions ?? []).map((c, i) => <p key={i} className="text-xs text-ink-dim">{c}</p>)}
    </div>
  );
}

function ProductList({ title, rows }: { title: string; rows: { title: string; units: number; sales_ex_tax: string }[] }) {
  return (
    <div>
      <p className="mb-1 text-[13px] font-semibold">{title}</p>
      {rows.length ? (
        <ul className="space-y-1 text-sm">{rows.map((p, i) => <li key={i}>{p.title}: {p.units} sold, {p.sales_ex_tax}</li>)}</ul>
      ) : (
        <p className="text-sm text-ink-dim">None.</p>
      )}
    </div>
  );
}

function Recommendation({ rec, onDecide }: { rec: GrowthRec; onDecide: (verb: string) => void }) {
  const open = rec.status === "proposed";
  return (
    <li className="glass space-y-2 px-4 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-semibold">{rec.title}</p>
        <StatusChip tone={open ? "warn" : rec.status === "approved" || rec.status === "done" ? "ok" : "cyan"}>{rec.status}</StatusChip>
      </div>
      <p className="text-sm">{rec.action}</p>
      <ul className="text-xs text-ink-dim">
        {rec.evidence.map((e, i) => <li key={i}>Evidence: {e.label} {e.value} ({e.basis})</li>)}
        {rec.data_gaps.map((g, i) => <li key={`g${i}`}>Data gap: {g}</li>)}
      </ul>
      <p className="text-xs"><b>Expected:</b> {rec.expected_effect} <b>Cost:</b> Rs {rec.cost}. <b>Risk:</b> {rec.risk}</p>
      {rec.delegate_to && <p className="text-xs text-ink-dim">Proposed to: {rec.delegate_to}{rec.job_id ? ` (task ${rec.job_id})` : " (only starts if you approve)"}</p>}
      {open && (
        <div className="flex gap-2">
          <button type="button" className="glass rounded-lg px-3 py-1 text-sm font-semibold" onClick={() => onDecide("approve")}>Approve</button>
          <button type="button" className="glass rounded-lg px-3 py-1 text-sm" onClick={() => onDecide("decline")}>Decline</button>
        </div>
      )}
    </li>
  );
}

export function Growth() {
  const { data, error, loading, reload } = useResource<GrowthDoc>("/api/growth", null, 60_000);
  const team = useResource<{ members?: { key: string; name: string; title: string; initials: string; colour: string; photo: string }[] }>("/api/team", null, 120_000);
  const kabir = team.data?.members?.find((m) => m.key === "growth");
  const [said, setSaid] = useState("");
  if (!data) return <Card title="Growth"><Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty></Card>;
  const decide = async (id: string, verb: string) => {
    const result = await change("POST", `/api/growth/recommendations/${encodeURIComponent(id)}/${verb}`, {});
    setSaid(result.message);
    reload();
  };
  const runNow = async (kind: string) => {
    setSaid("Reading the Business API...");
    const result = await change("POST", `/api/growth/run/${kind}`);
    setSaid(result.ok ? "Report refreshed." : result.message);
    reload();
  };
  const b = data.budget;
  const open = data.recommendations.filter((r) => r.status === "proposed");
  const rest = data.recommendations.filter((r) => r.status !== "proposed" && r.status !== "superseded").slice(0, 10);
  return (
    <div className="space-y-4">
      {kabir && (
        <div className="flex items-center gap-3" data-testid="growth-owner">
          <Face who={kabir} photo={kabir.photo} size="lg" />
          <p className="font-display text-base font-bold leading-tight">{kabir.name}<span className="block text-xs font-normal text-ink-dim">{kabir.title}</span></p>
        </div>
      )}
      {data.reels && <ReelsLine reels={data.reels} />}
      {said && <p role="status" className="text-sm text-ink-dim">{said}</p>}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="glass rounded-lg px-3 py-1.5 text-sm font-semibold" onClick={() => runNow("daily")}>Refresh daily report</button>
        <button type="button" className="glass rounded-lg px-3 py-1.5 text-sm font-semibold" onClick={() => runNow("weekly")}>Refresh weekly report</button>
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <Report title="Daily report" report={data.daily} />
        <Report title="Weekly report" report={data.weekly} />
      </div>
      <Card title="Recommendations" aside={<span className="text-xs text-ink-dim">{open.length} waiting for you</span>}>
        {open.length ? (
          <ul className="space-y-3">{open.map((r) => <Recommendation key={r.id} rec={r} onDecide={(v) => decide(r.id, v)} />)}</ul>
        ) : (
          <Empty>None. The numbers do not support a change right now.</Empty>
        )}
        {rest.length > 0 && (
          <ul className="mt-3 space-y-3">{rest.map((r) => <Recommendation key={r.id} rec={r} onDecide={() => undefined} />)}</ul>
        )}
      </Card>
      <Card title="Budget" aside={<Badge tone="bad">Paid advertising: {b.paid_ads}</Badge>}>
        <p className="text-sm">Rs {b.spent} of Rs {b.ceiling} used this month, Rs {b.remaining} left. Every spend needs your approval on Telegram.</p>
        {data.entries.length > 0 && (
          <ul className="mt-2 space-y-1 text-xs text-ink-dim">{data.entries.map((e) => <li key={e.id}>{e.at.slice(0, 10)}: Rs {e.amount} for {e.purpose}</li>)}</ul>
        )}
      </Card>
    </div>
  );
}

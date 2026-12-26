import { Table, stamp } from "../../components/kit";
import { Badge, Card, Empty } from "../../components/ui";
import type { MeasuredPost, Reading } from "../../lib/socialTypes";
import { MetricValue, TestBadge } from "./parts";

const STAGE_LABEL: Record<string, string> = { "48h": "At 48 hours", "7d": "At a week", manual: "Asked by hand" };

/** One reading: every metric, a missing one said as "not available" with the reason, never 0. */
export function ReadingCell({ reading }: { reading: Reading | undefined }) {
  if (!reading) return <span className="text-xs text-ink-dim">not read yet</span>;
  const entries = Object.entries(reading.metrics);
  const missing = entries.some(([, v]) => v === null);
  return (
    <span className="flex flex-col gap-0.5 text-sm">
      <span className="flex flex-wrap gap-x-3 gap-y-0.5">
        {entries.map(([name, value]) => <MetricValue key={name} name={name} value={value} />)}
      </span>
      {missing && reading.reason && <span className="text-xs text-warn">Not available: {reading.reason}</span>}
    </span>
  );
}

/** The stored numbers of each published post. The daily run fetches them; this page never asks the platform. */
export function Insights({ posts, zone }: { posts: MeasuredPost[]; zone: string }) {
  if (!posts.length) {
    return <Card accent="#00BFFF" title="Post numbers"><Empty>Nothing has been published yet, so there are no numbers.</Empty></Card>;
  }
  return (
    <Card accent="#00BFFF" title="Post numbers" aside={<span className="text-xs text-ink-dim">read by the daily run at about 48 hours and a week</span>}>
      <Table heads={["Post", "Platform", "Published", STAGE_LABEL["48h"], STAGE_LABEL["7d"]]}>
        {posts.map((p) => (
          <tr key={p.id} className="align-top">
            <td className="px-2 py-2">
              <span className="flex items-center gap-2">
                <TestBadge test={p.test} />
                {p.url && !p.test ? <a className="text-cyan underline" href={p.url} target="_blank" rel="noreferrer">{p.asset.title}</a> : p.asset.title}
              </span>
              {p.note && <span className="mt-1 block text-xs text-ink-dim">{p.note}</span>}
              {p.stages.manual && <span className="mt-1 block text-xs"><Badge>{STAGE_LABEL.manual}</Badge> <ReadingCell reading={p.stages.manual} /></span>}
            </td>
            <td className="px-2 py-2 capitalize">{p.platform}</td>
            <td className="whitespace-nowrap px-2 py-2">{p.published_at ? stamp(p.published_at, zone) : "-"}</td>
            <td className="px-2 py-2">{p.test ? "-" : <ReadingCell reading={p.stages["48h"]} />}</td>
            <td className="px-2 py-2">{p.test ? "-" : <ReadingCell reading={p.stages["7d"]} />}</td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

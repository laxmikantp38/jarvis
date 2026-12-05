import { Badge, Card, Empty } from "../components/ui";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import type { TodayPlan as Plan } from "../lib/workTypes";

const BAND_TONE: Record<string, string> = { P1: "bad", P2: "warn", P3: "cyan", P4: "dim" };

/** What to do now, the day around it, and what is worth dropping: the old Today and Ranking pages, as a card. */
export function TodayPlan() {
  const cue = useLive().overview?.last_event_id ?? 0;
  const { data, error, loading } = useResource<Plan>("/api/today", cue, 60_000);
  if (!data?.now) {
    return (
      <Card title="Today's plan">
        <Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty>
      </Card>
    );
  }
  const now = data.now;
  return (
    <Card title="Today's plan" aside={<span className="text-xs text-ink-dim">{data.capacity.planned} of {data.capacity.available} min planned</span>}>
      <section aria-label="Do this now">
        <p className="label">Do this now</p>
        {now.title ? (
          <>
            <p className="mt-1 flex flex-wrap items-center gap-2 text-sm font-semibold">
              {now.title}
              {now.band && <Badge tone={BAND_TONE[now.band] ?? "dim"}>{now.band}</Badge>}
            </p>
            <p className="mt-1 text-xs text-ink-dim">{now.reason}</p>
          </>
        ) : (
          <p className="mt-1 text-sm text-ink-dim">{now.reason || "Nothing to start."}</p>
        )}
      </section>
      <section aria-label="The day" className="mt-4">
        <p className="label">The day as planned</p>
        {data.plan.length === 0 ? (
          <p className="mt-1 text-sm text-ink-dim">Nothing scheduled. Capture some work and it appears here.</p>
        ) : (
          <ul className="mt-1 space-y-1">
            {data.plan.map((p, i) => (
              <li key={`${p.start}${i}`} className="flex gap-2 text-xs">
                <span className="w-11 shrink-0 text-ink-dim">{p.start}</span>
                <span className="min-w-0 flex-1 truncate">{p.title}</span>
                <span className="shrink-0 text-ink-dim">{p.minutes} min</span>
              </li>
            ))}
          </ul>
        )}
        {data.not_today.length > 0 && (
          <p className="mt-2 text-[11px] text-ink-dim">Not today: {data.not_today.map((d) => d.title).join(", ")}</p>
        )}
      </section>
      <section aria-label="Worth dropping" className="mt-4">
        <p className="label">Worth dropping</p>
        {data.worth_dropping.length === 0 ? (
          <p className="mt-1 text-sm text-ink-dim">Nothing stands out.</p>
        ) : (
          <ul className="mt-1 space-y-1.5">
            {data.worth_dropping.map((c, i) => (
              <li key={`${c.title}${i}`} className="text-xs">
                <span className="font-semibold">{c.title}</span> <Badge tone="warn">{c.suggestion}</Badge>
                <span className="block text-ink-dim">{c.why}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </Card>
  );
}

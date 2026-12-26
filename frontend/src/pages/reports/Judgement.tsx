import { Card, Empty } from "../../components/ui";
import { useResource } from "../../lib/resource";
import type { ReviewDoc } from "../../lib/reports";

const Loading = ({ title, error, loading }: { title: string; error: string; loading: boolean }) => (
  <Card title={title}><Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty></Card>
);

export function Review() {
  const { data, error, loading } = useResource<ReviewDoc>("/api/reports/review");
  if (!data) return <Loading title="Weekly review" error={error} loading={loading} />;
  return (
    <div className="space-y-4">
      <Card title="Three things for next week" aside={<span className="text-xs text-ink-dim">week of {data.week_of}</span>}>
        {data.focus.length ? (
          <ol className="space-y-2 text-sm">
            {data.focus.map((f, i) => (
              <li key={i} className="flex gap-3"><span className="font-display font-extrabold text-cyan">{i + 1}</span><span>{f}</span></li>
            ))}
          </ol>
        ) : (
          <Empty>Not enough yet. A week of real use and this will have an opinion.</Empty>
        )}
      </Card>
      <div className="grid gap-4 xl:grid-cols-2">
        {data.sections.map((s, i) => (
          <Card key={`${i}-${s.heading}`} title={s.heading}>
            {s.lines.length ? (
              <ul className="space-y-1 text-sm">{s.lines.map((l, i) => <li key={i}>{l}</li>)}</ul>
            ) : (
              <Empty>{s.unknown || "Nothing recorded."}</Empty>
            )}
          </Card>
        ))}
      </div>
    </div>
  );
}

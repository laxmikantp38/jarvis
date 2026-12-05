import { Table } from "../../components/kit";
import { Card, Empty } from "../../components/ui";
import { useResource } from "../../lib/resource";
import type { FeedbackMember, FeedbackWindow } from "../../lib/types";
import { ICON } from "../command/parts";

function rate(window: FeedbackWindow): string {
  if (!window.rated) return "-";
  return `${window.poor_rate ?? 0}% (${window.poor} of ${window.rated})`;
}

/** The owner's ratings per employee: how often a reply was marked poor, over 7 and 30 days, and why. */
export function Feedback() {
  const stats = useResource<{ members: FeedbackMember[] }>("/api/feedback/stats", null, 60_000);
  const members = stats.data?.members ?? [];
  return (
    <Card icon={ICON.check} accent="#00BFFF" title="Correction rate by employee">
      {stats.error && !stats.data && <Empty>Feedback is not available: {stats.error}</Empty>}
      {stats.data && !members.length && (
        <Empty>No replies rated yet. Hover a reply in a conversation and tap the thumbs, or use the buttons on Telegram.</Empty>
      )}
      {members.length > 0 && (
        <Table heads={["Employee", "Poor, last 7 days", "Poor, last 30 days", "Latest reasons"]}>
          {members.map((m) => (
            <tr key={m.member} className="align-top">
              <td className="px-2 py-2">{m.name}</td>
              <td className="px-2 py-2 whitespace-nowrap">{rate(m.days_7)}</td>
              <td className="px-2 py-2 whitespace-nowrap">{rate(m.days_30)}</td>
              <td className="px-2 py-2 text-xs text-ink-dim">
                {m.reasons.length ? (
                  <ul className="list-disc space-y-0.5 pl-4">
                    {m.reasons.map((r, i) => (
                      <li key={`${m.member}${i}`}>{r}</li>
                    ))}
                  </ul>
                ) : (
                  "-"
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
      <p className="mt-2 text-xs text-ink-dim">
        A poor mark with a reason is kept as a lesson in that workspace's memory. Prompts, tools, permissions and models never change on their own.
      </p>
    </Card>
  );
}

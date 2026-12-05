import { Link } from "react-router-dom";
import { Table, stamp } from "../../components/kit";
import { Badge, Card, Empty } from "../../components/ui";
import type { WorkspaceDoc } from "../../lib/workspaceTypes";

const TONE: Record<string, string> = { published: "ok", partial: "warn", failed: "bad", rejected: "dim", queued: "warn" };

export function Files({ doc, zone }: { doc: WorkspaceDoc; zone: string }) {
  if (!doc.project.brand) {
    return (
      <Card accent="#00BFFF" title="Files & assets">
        <Empty>
          {doc.project.name} has no marketing brand, so no marketing creative is made for it here.
          {doc.project.division === "personal" && (
            <> Footage, reels and thumbnails live in <Link className="text-cyan underline" to="/creator">Personal Creator Studio</Link>.</>
          )}
        </Empty>
      </Card>
    );
  }
  return (
    <Card accent="#00BFFF" title="Marketing and creative assets">
      {doc.assets.length === 0 ? (
        <Empty>Nothing made yet for {doc.project.brand}. Creative appears here as the team makes it.</Empty>
      ) : (
        <Table heads={["Preview", "Title", "Kind", "Status", "Made", "Live on"]}>
          {doc.assets.map((a) => (
            <tr key={a.id} className="align-middle">
              <td className="px-2 py-2">
                {a.kind === "image" && a.path ? (
                  <img src={`/media/${a.path}`} alt="" loading="lazy" className="h-12 w-12 rounded-lg object-cover" />
                ) : (
                  <span className="grid h-12 w-12 place-items-center rounded-lg bg-white/5 text-xs text-ink-dim">{a.kind}</span>
                )}
              </td>
              <td className="px-2 py-2">{a.title || a.id}</td>
              <td className="px-2 py-2">{a.kind}</td>
              <td className="px-2 py-2"><Badge tone={TONE[a.status] ?? "dim"}>{a.status}</Badge></td>
              <td className="px-2 py-2 whitespace-nowrap">{stamp(a.created_at, zone)}</td>
              <td className="px-2 py-2">
                {Object.keys(a.published).length
                  ? Object.entries(a.published).map(([platform, url]) => (
                      <a key={platform} className="mr-2 text-cyan underline" href={url.split("|")[0]} target="_blank" rel="noreferrer">{platform}</a>
                    ))
                  : "-"}
              </td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}

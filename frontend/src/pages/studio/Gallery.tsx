import { useState } from "react";
import { Action } from "../../components/Action";
import { PillTabs } from "../../components/PillTabs";
import { BUTTON, ago } from "../../components/kit";
import { Badge, Card, Empty } from "../../components/ui";
import { change } from "../../lib/api";
import { STATUS_TONE, canAct } from "../../lib/studio";
import type { BrandKit, StudioAsset } from "../../lib/studio";

/** Says what a video is: edited stills are never presented as AI footage. */
export function GeneratorBadge({ generator }: { generator: string }) {
  if (generator === "template") return <p className="mt-1"><Badge tone="warn">Template video (not AI footage)</Badge></p>;
  if (generator === "motion-edit") return <p className="mt-1"><Badge tone="warn">Edited from product photos (not AI footage)</Badge></p>;
  if (generator === "nvidia-cosmos") return <p className="mt-1"><Badge tone="cyan">AI footage (NVIDIA Cosmos)</Badge></p>;
  if (generator === "higgsfield-seedance") return <p className="mt-1"><Badge tone="cyan">AI footage (Higgsfield Seedance)</Badge></p>;
  return null;
}

/** Deleting is final; a post already live stays on the platform, so say that first. */
function deleteWarning(asset: StudioAsset, isLive: boolean): string {
  const base = `Delete "${asset.title}" completely? Its file, scheduled posts and results are removed and cannot be brought back.`;
  return isLive ? `${base}\n\nIt is already live on ${Object.keys(asset.published).join(", ")}: those posts stay there; remove them on the platform if you want them gone.` : base;
}

function AssetCard({ asset, done }: { asset: StudioAsset; done: (message: string) => void }) {
  const live = Object.entries(asset.published);
  const failed = Object.entries(asset.errors);
  return (
    <li className="glass flex flex-col gap-3 p-3">
      {asset.kind === "video" ? (
        <video className="aspect-[9/16] max-h-[26rem] w-full rounded-lg bg-black object-contain" controls preload="metadata" src={asset.url} aria-label={`Video: ${asset.title}`} />
      ) : (
        <img className="max-h-[26rem] w-full rounded-lg bg-black object-contain" src={asset.url} alt={asset.title} loading="lazy" />
      )}
      <div className="min-w-0">
        <p className="flex items-start justify-between gap-2">
          <span className="font-semibold">{asset.title}</span>
          <Badge tone={STATUS_TONE[asset.status] ?? "dim"}>{asset.status}</Badge>
        </p>
        <p className="text-xs text-ink-dim">{asset.brand_name} · {ago(asset.created_at)}{asset.provider ? ` · ${asset.provider}` : ""}</p>
        {asset.kind === "video" && <GeneratorBadge generator={asset.generator} />}
        {asset.caption && <p className="mt-2 text-sm">{asset.caption}</p>}
        {asset.notes.length > 0 && <p className="mt-1 text-xs text-ink-dim">{asset.notes.join(" · ")}</p>}
        {live.map(([platform, url]) => (
          <p key={platform} className="mt-1 text-xs">
            Live on <a className="text-cyan underline" href={url} target="_blank" rel="noreferrer">{platform}</a>
          </p>
        ))}
        {asset.status === "partial" && <p className="mt-1 text-xs text-warn">Not on every account yet: Approve &amp; publish sends it only where it is missing.</p>}
        {failed.map(([platform, why]) => <p key={platform} className="mt-1 text-xs text-bad">{platform}: {why}</p>)}
      </div>
      <div className="mt-auto flex flex-wrap gap-2">
        {canAct(asset.status) && (
          <>
            <Action
              label="Approve & publish"
              confirm={`Publish "${asset.title}" to ${asset.brand_name}'s connected accounts?`}
              run={() => change("POST", `/api/studio/assets/${encodeURIComponent(asset.id)}/publish`)}
              done={done}
            />
            <Action
              label="Reject"
              run={() => change("POST", `/api/studio/assets/${encodeURIComponent(asset.id)}/reject`)}
              done={done}
            />
          </>
        )}
        <Action
          label="Delete"
          className={`${BUTTON} text-bad`}
          confirm={deleteWarning(asset, live.length > 0)}
          run={() => change("POST", `/api/studio/assets/${encodeURIComponent(asset.id)}/delete`)}
          done={done}
        />
      </div>
    </li>
  );
}

const FILTERS = [
  ["todo", "To publish"],
  ["published", "Published"],
] as const;
type Filter = (typeof FILTERS)[number][0];

/** Published means live on every connected account; everything else is still on his list. */
const isDone = (asset: StudioAsset): boolean => asset.status === "published";

export function Gallery({ title, assets, none, done, note }: {
  title: string; assets: StudioAsset[]; none: string; done: (message: string) => void; note?: string;
}) {
  const [filter, setFilter] = useState<Filter>("todo");
  const published = assets.filter(isDone);
  const todo = assets.filter((a) => !isDone(a));
  const shown = filter === "published" ? published : todo;
  const counts: Record<Filter, number> = { todo: todo.length, published: published.length };
  return (
    <Card title={title}>
      {note && <p className="mb-3 text-sm text-ink-dim">{note}</p>}
      <div className="mb-4">
        <PillTabs
          label={`${title} filter`}
          tabs={FILTERS.map(([id, text]) => [id, `${text} (${counts[id]})`] as const)}
          value={filter}
          onPick={setFilter}
        />
      </div>
      {shown.length ? (
        <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
          {shown.map((a) => <AssetCard key={a.id} asset={a} done={done} />)}
        </ul>
      ) : (
        <Empty>{filter === "published" ? "Nothing is live on every account yet." : assets.length ? "Everything here is published." : none}</Empty>
      )}
    </Card>
  );
}

/** Brand kits, read-only: the colours, voice and accounts a render is made from. */
export function Templates({ brands }: { brands: BrandKit[] }) {
  if (!brands.length) return <Card title="Templates"><Empty>No brand kit is configured.</Empty></Card>;
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      {brands.map((b) => (
        <Card key={b.key} title={b.name} aside={<a className="text-xs text-cyan underline" href={b.site} target="_blank" rel="noreferrer">{b.site.replace(/^https?:\/\//, "")}</a>}>
          <div className="space-y-3 text-sm">
            <p className="flex gap-2" aria-label="Brand colours">
              {Object.entries(b.colours).map(([name, hex]) => (
                <span key={name} className="flex flex-col items-center gap-1 text-[11px] text-ink-dim">
                  <span className="h-9 w-9 rounded-lg border border-white/20" style={{ background: hex }} />
                  {name}
                </span>
              ))}
            </p>
            {b.tagline && <p><span className="text-ink-dim">Tagline: </span>{b.tagline}</p>}
            {b.voice && <p><span className="text-ink-dim">Voice: </span>{b.voice}</p>}
            {b.audience && <p><span className="text-ink-dim">Audience: </span>{b.audience}</p>}
            {b.hashtags.length > 0 && <p className="text-xs text-cyan">{b.hashtags.join(" ")}</p>}
            <p className="flex flex-wrap gap-2">
              <Badge tone={b.has_logo ? "ok" : "warn"}>{b.has_logo ? "logo ready" : "no logo file"}</Badge>
              <Badge tone={b.has_end_card ? "ok" : "dim"}>{b.has_end_card ? "end card ready" : "no end card"}</Badge>
              <Badge tone={b.platforms.length ? "ok" : "dim"}>{b.platforms.length ? `connected: ${b.platforms.join(", ")}` : "no account connected"}</Badge>
            </p>
          </div>
        </Card>
      ))}
    </div>
  );
}

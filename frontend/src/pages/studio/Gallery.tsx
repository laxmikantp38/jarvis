import { Action } from "../../components/Action";
import { ago } from "../../components/kit";
import { Badge, Card, Empty } from "../../components/ui";
import { change } from "../../lib/api";
import { STATUS_TONE, canAct } from "../../lib/studio";
import type { BrandKit, StudioAsset } from "../../lib/studio";

/** Says what a video is: edited stills are never presented as AI footage. */
export function GeneratorBadge({ generator }: { generator: string }) {
  if (generator === "template") return <p className="mt-1"><Badge tone="warn">Template video (not AI footage)</Badge></p>;
  if (generator === "nvidia-cosmos") return <p className="mt-1"><Badge tone="cyan">AI footage (NVIDIA Cosmos)</Badge></p>;
  return null;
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
        {failed.map(([platform, why]) => <p key={platform} className="mt-1 text-xs text-bad">{platform}: {why}</p>)}
      </div>
      {canAct(asset.status) && (
        <div className="mt-auto flex flex-wrap gap-2">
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
        </div>
      )}
    </li>
  );
}

export function Gallery({ title, assets, none, done, note }: {
  title: string; assets: StudioAsset[]; none: string; done: (message: string) => void; note?: string;
}) {
  return (
    <Card title={title}>
      {note && <p className="mb-3 text-sm text-ink-dim">{note}</p>}
      {assets.length ? (
        <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
          {assets.map((a) => <AssetCard key={a.id} asset={a} done={done} />)}
        </ul>
      ) : (
        <Empty>{none}</Empty>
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

import { useEffect, useState } from "react";
import { Brand } from "../../components/Brand";
import type { StudioAsset } from "../../lib/studio";

/** The preview: the latest real video in a phone-sized 9:16 frame, with its brand and small thumbnails of the others under it, and an honest empty state. */
export function Preview({ videos, space, spaceName }: { videos: StudioAsset[]; space: string; spaceName: string }) {
  const [pickedId, setPicked] = useState("");
  useEffect(() => { if (pickedId && !videos.some((v) => v.id === pickedId)) setPicked(""); }, [videos, pickedId]);
  const shown = videos.find((v) => v.id === pickedId) ?? videos[0];
  const brand = shown?.brand || space;
  const brandName = shown?.brand_name || spaceName;
  return (
    <section className="glass flex flex-col items-center gap-4 self-start p-4" aria-label="Video preview">
      <div className="relative aspect-[9/16] h-[min(55rem,88vh)] shrink-0 rounded-[2rem] border-[5px] border-white/15 bg-black p-1 shadow-[0_0_28px_rgba(0,191,255,0.25)]">
        <span className="pointer-events-none absolute left-1/2 top-2.5 z-10 h-1.5 w-14 -translate-x-1/2 rounded-full bg-white/20" aria-hidden />
        <div className="h-full w-full overflow-hidden rounded-[1.6rem] bg-[#050d18]">
          {shown ? (
            <video key={shown.id} className="h-full w-full object-contain" controls preload="metadata" src={shown.url} aria-label={`Preview: ${shown.title}`} />
          ) : (
            <div className="grid h-full place-items-center bg-[radial-gradient(circle_at_50%_40%,#12365a,#050d18_70%)] text-center">
              <div className="flex flex-col items-center gap-3 px-4">
                <span className="grid h-14 w-14 place-items-center rounded-full border border-cyan/60 bg-cyan/10 shadow-[0_0_24px_rgba(0,191,255,0.4)]">
                  <svg width="22" height="22" viewBox="0 0 24 24" fill="#00BFFF" aria-hidden><path d="M8 5v14l11-7z" /></svg>
                </span>
                <p className="text-xs text-ink-dim">No video yet. Choose a product, set up the video and press Generate Video.</p>
              </div>
            </div>
          )}
        </div>
      </div>
      <div className="flex w-full min-w-0 flex-col items-center gap-3">
        {brand && (
          <span className="flex items-center gap-2 rounded-xl bg-navy-950/70 py-1 pl-1 pr-3">
            <Brand space={brand} name={brandName || brand} size={34} />
            <span className="font-display text-sm font-bold">{brandName}</span>
          </span>
        )}
        {shown && <p className="line-clamp-2 text-sm text-ink-dim">{shown.title}</p>}
        {videos.length > 1 && (
          <ul className="flex flex-wrap justify-center gap-2" aria-label="Other videos">
            {videos.slice(0, 6).map((v) => (
              <li key={v.id}>
                <button
                  type="button"
                  aria-label={`Show ${v.title}`}
                  aria-pressed={v.id === shown?.id}
                  onClick={() => setPicked(v.id)}
                  className={`block overflow-hidden rounded-lg border ${v.id === shown?.id ? "border-cyan shadow-[0_0_12px_rgba(0,191,255,0.5)]" : "border-white/15"}`}
                >
                  <video className="aspect-[9/16] h-24 bg-black object-cover" preload="auto" muted src={`${v.url}#t=0.5`} aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

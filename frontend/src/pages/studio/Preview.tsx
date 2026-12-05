import { useEffect, useState } from "react";
import { Brand } from "../../components/Brand";
import type { StudioAsset } from "../../lib/studio";

/** The big preview: the latest real video with its brand badge, a strip of the others, and an honest empty state. */
export function Preview({ videos, space, spaceName }: { videos: StudioAsset[]; space: string; spaceName: string }) {
  const [pickedId, setPicked] = useState("");
  useEffect(() => { if (pickedId && !videos.some((v) => v.id === pickedId)) setPicked(""); }, [videos, pickedId]);
  const shown = videos.find((v) => v.id === pickedId) ?? videos[0];
  const brand = shown?.brand || space;
  const brandName = shown?.brand_name || spaceName;
  return (
    <section className="glass flex flex-1 flex-col overflow-hidden p-3" aria-label="Video preview">
      <div className="relative min-h-[16rem] flex-1 overflow-hidden rounded-xl bg-[#050d18]">
        {shown ? (
          <video key={shown.id} className="h-full w-full object-contain" controls preload="metadata" src={shown.url} aria-label={`Preview: ${shown.title}`} />
        ) : (
          <div className="grid h-full place-items-center bg-[radial-gradient(circle_at_50%_40%,#12365a,#050d18_70%)] text-center">
            <div className="flex flex-col items-center gap-3 px-6">
              <span className="grid h-16 w-16 place-items-center rounded-full border border-cyan/60 bg-cyan/10 shadow-[0_0_24px_rgba(0,191,255,0.4)]">
                <svg width="26" height="26" viewBox="0 0 24 24" fill="#00BFFF" aria-hidden><path d="M8 5v14l11-7z" /></svg>
              </span>
              <p className="text-sm text-ink-dim">No video yet. Choose a product, set up the video and press Generate Video.</p>
            </div>
          </div>
        )}
        {brand && (
          <span className="pointer-events-none absolute right-3 top-3 flex items-center gap-2 rounded-xl bg-navy-950/70 py-1 pl-1 pr-3 backdrop-blur">
            <Brand space={brand} name={brandName || brand} size={34} />
            <span className="font-display text-sm font-bold">{brandName}</span>
          </span>
        )}
      </div>
      {videos.length > 1 && (
        <ul className="mt-3 grid grid-cols-4 gap-3" aria-label="Other videos">
          {videos.slice(0, 4).map((v) => (
            <li key={v.id}>
              <button
                type="button"
                aria-label={`Show ${v.title}`}
                aria-pressed={v.id === shown?.id}
                onClick={() => setPicked(v.id)}
                className={`block w-full overflow-hidden rounded-lg border ${v.id === shown?.id ? "border-cyan shadow-[0_0_12px_rgba(0,191,255,0.5)]" : "border-white/15"}`}
              >
                <video className="h-20 w-full bg-black object-cover" preload="auto" muted src={`${v.url}#t=0.5`} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

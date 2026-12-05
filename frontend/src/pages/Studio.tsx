import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { PillTabs } from "../components/PillTabs";
import { Card, Empty } from "../components/ui";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import { studioUrl } from "../lib/studio";
import type { StudioDoc } from "../lib/studio";
import { Gallery, Templates } from "./studio/Gallery";
import { Preview } from "./studio/Preview";
import { Wizard } from "./studio/Wizard";

const TABS = [
  ["create", "Create Video"],
  ["videos", "My Videos"],
  ["assets", "Assets"],
  ["templates", "Templates"],
] as const;
type Tab = (typeof TABS)[number][0];

const isTab = (value: string | null): value is Tab => TABS.some(([id]) => id === value);

const SLIDESHOW_NOTE =
  "Videos are template videos: captioned stills from the product's own photos, with a voiceover. They are not AI footage.";

/** Content Studio: make a business video from a real product, then approve, publish or reject what was made. */
export function Studio() {
  const [params, setParams] = useSearchParams();
  const asked = params.get("tab");
  const tab: Tab = isTab(asked) ? asked : "create";
  const { project, lastEvent, refresh } = useLive();
  // A finished job may have made a new asset: that is the cue to read the list again.
  const cue = lastEvent && /^(task|agent)\./.test(lastEvent.type) ? lastEvent.id : null;
  const { data, error, loading, reload } = useResource<StudioDoc>(studioUrl(project), cue, 60_000);
  const [note, setNote] = useState("");
  const space = data?.workspaces.find((w) => w.key === project);

  const pick = (next: Tab) => setParams(next === "create" ? {} : { tab: next }, { replace: true });
  const done = (message: string) => {
    setNote(message);
    reload();
    refresh();
  };
  const sent = (message: string) => {
    done(message);
    pick("videos");
  };

  return (
    <div className={`flex ${"min-h-[calc(100vh-16rem)]"} flex-col gap-4`}>
      <OfficeBackdrop />
      <PillTabs label="Content Studio" tabs={TABS} value={tab} onPick={pick} />
      {note && <p role="status" className="glass px-4 py-2 text-sm text-ok">{note}</p>}
      {error && data && <p role="alert" className="text-sm text-warn">Could not refresh: {error}</p>}
      {!data ? (
        <Card><Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty></Card>
      ) : (
        <>
          {/* Kept mounted (just hidden) so a half-made video survives a look at My Videos. */}
          <div className={tab === "create" ? "flex flex-1 flex-col" : "hidden"}>
            <Wizard
              studio={data}
              initialProject={project}
              sent={sent}
              preview={<Preview videos={data.videos} space={space?.key ?? ""} spaceName={space?.name ?? ""} />}
            />
          </div>
          {tab === "videos" && (
            <Gallery
              title="My Videos"
              assets={data.videos}
              done={done}
              none="No video yet. Make one in Create Video and it appears here when the manager finishes."
              note={data.makers.animates ? undefined : SLIDESHOW_NOTE}
            />
          )}
          {tab === "assets" && <Gallery title="Assets" assets={data.images} done={done} none="No image yet. The manager makes posts as part of the daily plan." />}
          {tab === "templates" && <Templates brands={data.brands} />}
        </>
      )}
    </div>
  );
}

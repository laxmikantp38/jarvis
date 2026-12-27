import { useEffect, useState } from "react";
import { isResting } from "./rest";

export interface CameraBody {
  on?: boolean;
  wanted?: boolean;
  problem?: string;
  /** Which camera it is, e.g. "CAM-01". */
  id?: string;
}

export const CAMERA_URL = "/api/identity/camera";
const SMALL_MS = 1000;
const LARGE_MS = 160;
const RESTING_MS = 3000;

/**
 * What the camera sees now, as an image address; "" when there is nothing. Asked again only after the last
 * picture came, about once a second; `watched` (the large view) makes it about six a second.
 */
export function useCameraPicture(on: boolean, watched: boolean): string {
  const [url, setUrl] = useState("");
  useEffect(() => {
    if (!on) return;
    let gone = false;
    let timer = 0;
    let shown = "";
    const show = (next: string) => {
      const old = shown;
      shown = next;
      setUrl(next);
      // Kept a moment, so the picture on screen is never the one taken away.
      if (old) window.setTimeout(() => URL.revokeObjectURL(old), 500);
    };
    const look = async () => {
      if (!document.hidden) {
        try {
          const answer = await fetch(`${CAMERA_URL}/picture${watched ? "?watched=true" : ""}`, { cache: "no-store" });
          const picture = answer.status === 200 ? await answer.blob() : null;
          if (gone) return;
          if (picture) show(URL.createObjectURL(picture));
          else if (shown) show("");
        } catch {
          if (!gone && shown) show("");
        }
      }
      if (!gone) timer = window.setTimeout(() => void look(), watched ? LARGE_MS : isResting() ? RESTING_MS : SMALL_MS);
    };
    void look();
    return () => {
      gone = true;
      window.clearTimeout(timer);
      if (shown) URL.revokeObjectURL(shown);
      setUrl("");
    };
  }, [on, watched]);
  return url;
}

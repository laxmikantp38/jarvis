import { useState } from "react";
import { change } from "../../lib/api";
import { useResource } from "../../lib/resource";
import { Chip, ITEM } from "./Chip";

const ICON = "M4 8h3l2-3h6l2 3h3v11H4zM12 16a3 3 0 100-6 3 3 0 000 6z";

interface CameraBody {
  on?: boolean;
  wanted?: boolean;
  problem?: string;
}

/** Whether the camera is open, and its switch. On by default; his "off" is remembered. */
export function CameraChip() {
  const camera = useResource<CameraBody>("/api/identity/camera", null, 3000);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const { data } = camera;
  const known = typeof data?.on === "boolean";
  const on = data?.on === true;
  const wanted = data?.wanted === true;
  const missing = known && !on && wanted;
  const value = !known ? "Unknown" : on ? "On" : missing ? "Missing" : "Off";
  const detail = !known ? "not known: the service has not answered" : on ? "on" : missing ? "not found" : "off";

  const flip = async () => {
    setBusy(true);
    const result = await change("POST", "/api/identity/camera", { on: !wanted });
    setBusy(false);
    setSaid(result.ok ? "" : result.message);
    camera.reload();
  };

  return (
    <Chip caption="Camera" value={value} detail={detail} icon={ICON} tone={on ? "ok" : missing ? "warn" : "dim"} testid="camera-status" said={said} onDismiss={() => setSaid("")}>
      {(close) => (
        <>
          <p className="font-semibold">The camera is {detail}.</p>
          <p className="mt-1 text-xs text-ink-dim">
            {missing && data?.problem ? data.problem : "It lets your personal assistant see you while you talk. Pictures go to the online voice model only during that talk, and are never saved."}
          </p>
          {known && (
            <button type="button" className={`${ITEM} mt-2 border border-white/15`} disabled={busy} onClick={() => { close(); void flip(); }}>
              {wanted ? "Turn camera off" : "Turn camera on"}
            </button>
          )}
        </>
      )}
    </Chip>
  );
}

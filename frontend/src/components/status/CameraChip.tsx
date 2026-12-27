import { Link } from "react-router-dom";
import { useResource } from "../../lib/resource";
import { Chip } from "./Chip";

const ICON = "M4 8h3l2-3h6l2 3h3v11H4zM12 16a3 3 0 100-6 3 3 0 000 6z";

/** Whether the camera is open. It opens only for a picture the owner asked for. */
export function CameraChip() {
  const { data } = useResource<{ on?: boolean }>("/api/identity/camera", null, 3000);
  const known = typeof data?.on === "boolean";
  const on = data?.on === true;
  const value = !known ? "Unknown" : on ? "On" : "Off";
  const detail = !known ? "not known: the service has not answered" : on ? "on" : "off";
  return (
    <Chip caption="Camera" value={value} detail={detail} icon={ICON} tone={on ? "bad" : "dim"} testid="camera-status">
      {(close) => (
        <>
          <p className="font-semibold">The camera is {detail}.</p>
          <p className="mt-1 text-xs text-ink-dim">It opens only while a picture is taken for recognition, and closes at once.</p>
          <Link to="/settings?section=people" onClick={close} className="mt-2 inline-block text-xs font-semibold text-cyan underline">People and voices</Link>
        </>
      )}
    </Chip>
  );
}

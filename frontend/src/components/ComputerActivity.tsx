import { useState } from "react";
import { Link } from "react-router-dom";
import { change } from "../lib/api";
import { TOOL_LABEL, type Running } from "../lib/computer";
import { useResource } from "../lib/resource";
import { Chip, ITEM, type Tone } from "./status/Chip";

const POLL_MS = 3000;
const ICON = "M3 5h18v11H3zM9 20h6M12 16v4";

interface Indicator {
  enabled?: boolean;
  held?: string;
  running?: Running[];
}

/** Computer control in the top bar: off, ready or acting, with what is running and a Stop. */
export function ComputerActivity() {
  const { data, reload } = useResource<Indicator>("/api/computer/indicator", null, POLL_MS);
  const [said, setSaid] = useState("");
  const running = data?.running ?? [];
  const known = typeof data?.enabled === "boolean";
  const acting = running.length > 0;
  const [value, detail, tone]: [string, string, Tone] = acting
    ? ["Acting", `acting: ${running.length > 1 ? `${running.length} actions` : (TOOL_LABEL[running[0].tool] ?? running[0].tool)}`, "warn"]
    : !known
      ? ["Unknown", "not known: the service has not answered", "dim"]
      : !data?.enabled
        ? ["Off", "off", "dim"]
        : data.held
          ? ["Held", `held: ${data.held}`, "warn"]
          : ["Ready", "ready", "ok"];

  const stop = async () => {
    const result = await change("POST", "/api/computer/stop");
    setSaid(result.message);
    reload();
  };

  return (
    <Chip caption="Control" value={value} detail={detail} icon={ICON} tone={tone} testid="computer-activity" data={{ "data-state": value.toLowerCase() }} said={said} onDismiss={() => setSaid("")}>
      {(close) => (
        <>
          <p className="font-semibold">Computer control is {detail}.</p>
          {running.map((r, i) => (
            <p key={`${r.tool}-${i}`} className="mt-1 break-words text-xs text-ink-dim">{TOOL_LABEL[r.tool] ?? r.tool}: {r.target}</p>
          ))}
          {acting && <button type="button" className={`${ITEM} mt-1 text-bad`} onClick={() => { close(); void stop(); }}>Stop these actions</button>}
          <Link to="/desktop" onClick={close} className="mt-2 inline-block text-xs font-semibold text-cyan underline">Desktop Control</Link>
        </>
      )}
    </Chip>
  );
}

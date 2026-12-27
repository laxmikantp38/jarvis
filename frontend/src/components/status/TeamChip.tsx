import { useState } from "react";
import { change } from "../../lib/api";
import { fetchTalking, useTalking } from "../../lib/talking";
import { Chip, ITEM } from "./Chip";

const ICON = "M4 18v-2a4 4 0 014-4h1a4 4 0 014 4v2M8.5 9a2.5 2.5 0 100-5 2.5 2.5 0 000 5M17 8v8M20 8v8";

/** Whether the team is working or waiting for the owner's talk to end, and his hand on it. */
export function TeamChip() {
  const state = useTalking();
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const paused = state?.paused === true;
  const late = state?.not_paused ?? [];
  const value = !state ? "Unknown" : paused ? "Paused" : "Running";

  const set = async (what: "pause" | "resume") => {
    setBusy(true);
    const result = await change("POST", "/api/talking", { do: what });
    setBusy(false);
    setSaid(result.ok ? "" : result.message);
    void fetchTalking();
  };

  return (
    <Chip caption="Team" value={value} detail={value.toLowerCase()} icon={ICON} tone={!state ? "dim" : paused ? "warn" : "ok"} testid="team-status" said={said} onDismiss={() => setSaid("")}>
      {(close) => (
        <>
          <p className="font-semibold">{state?.text || "Not known: the service has not answered."}</p>
          <p className="mt-1 text-xs text-ink-dim">
            {paused && state?.forced === "paused"
              ? "Paused by you. It waits until you resume it."
              : paused
                ? "Work goes on by itself, where it stopped, once you have been quiet for a while."
                : "Work pauses by itself while you talk or write to the team."}
          </p>
          {paused && state && state.held.length > 0 && <p className="mt-1 text-xs text-ink-dim">Waiting: {[...new Set(state.held)].join(", ")}</p>}
          {paused && late.length > 0 && <p className="mt-1 text-xs text-ink-dim">Finishing a step first: {[...new Set(late)].join(", ")}</p>}
          {state && (
            <button type="button" className={`${ITEM} mt-2 border border-white/15`} disabled={busy} onClick={() => { close(); void set(paused ? "resume" : "pause"); }}>
              {paused ? "Resume team" : "Pause team"}
            </button>
          )}
        </>
      )}
    </Chip>
  );
}

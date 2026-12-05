import { useState } from "react";
import { rateReply } from "../lib/api";
import type { TalkLine } from "../lib/types";

const UP = "\u{1F44D}";
const DOWN = "\u{1F44E}";

/**
 * Small good / poor icons under an employee's reply, shown on hover. A poor mark is stored at once;
 * the one-line "what was wrong" that follows replaces it with the reason, which the team then remembers.
 */
export function RateReply({ line }: { line: TalkLine }) {
  const [rated, setRated] = useState<"" | "good" | "poor">("");
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState("");
  const [rule, setRule] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const target = line.id ? { message_id: line.id } : { job_id: line.job };

  const send = async (rating: "good" | "poor", why = "", correction = false) => {
    setBusy(true);
    const result = await rateReply(target, rating, why, correction);
    setBusy(false);
    if (!result.ok) {
      setNote(result.message);
      return false;
    }
    setRated(rating);
    setNote(result.message);
    return true;
  };

  const poor = async () => {
    if (await send("poor")) {
      setNote("");
      setAsking(true);
    }
  };

  const explain = async () => {
    if (reason.trim() && !(await send("poor", reason.trim(), rule))) return;
    setAsking(false);
    if (!reason.trim()) setNote("Noted.");
  };

  const shown = rated || asking ? "opacity-100" : "opacity-0 group-hover:opacity-100 focus-within:opacity-100";
  return (
    <div className={`mt-0.5 flex flex-col gap-1 px-1 text-xs text-ink-dim transition-opacity ${shown}`}>
      <div className="flex items-center gap-1">
        <button
          type="button"
          aria-label="Good reply"
          aria-pressed={rated === "good"}
          disabled={busy}
          className={`rounded px-1 hover:bg-white/10 ${rated === "good" ? "bg-cyan/20" : ""}`}
          onClick={() => void send("good")}
        >
          {UP}
        </button>
        <button
          type="button"
          aria-label="Poor reply"
          aria-pressed={rated === "poor"}
          disabled={busy}
          className={`rounded px-1 hover:bg-white/10 ${rated === "poor" ? "bg-bad/20" : ""}`}
          onClick={() => void poor()}
        >
          {DOWN}
        </button>
        {note && <span role="status">{note}</span>}
      </div>
      {asking && (
        <form
          className="flex flex-wrap items-center gap-1.5"
          onSubmit={(e) => {
            e.preventDefault();
            void explain();
          }}
        >
          <input
            autoFocus
            aria-label="What was wrong"
            placeholder="What was wrong? (one line, optional)"
            maxLength={500}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            className="min-w-[14rem] flex-1 rounded-md border border-white/10 bg-black/30 px-2 py-1 text-ink"
          />
          <label className="flex items-center gap-1">
            <input type="checkbox" checked={rule} onChange={(e) => setRule(e.target.checked)} />
            Keep as a rule
          </label>
          <button type="submit" disabled={busy} className="rounded-md bg-cyan/25 px-2 py-1 hover:bg-cyan/40 disabled:opacity-50">
            {reason.trim() ? "Send" : "Skip"}
          </button>
        </form>
      )}
    </div>
  );
}

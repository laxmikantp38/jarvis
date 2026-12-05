import { useState } from "react";
import { BUTTON } from "../../components/kit";
import { change, getJson } from "../../lib/api";
import type { AiHistoryEntry, AiRegistry } from "../../lib/types";

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

/** Earlier versions of one model list, loaded when opened, each with a Restore button. */
export function ListHistory({ member, reg, done }: { member: string; reg: AiRegistry; done: (message: string) => void }) {
  const [rows, setRows] = useState<AiHistoryEntry[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(0);
  const labels = Object.fromEntries(reg.models.map((m) => [m.ref, m.label || m.model_id]));

  const load = async () => {
    try {
      const body = await getJson<{ history: AiHistoryEntry[] }>(`/api/ai/history?member=${encodeURIComponent(member)}`);
      setRows(body.history);
      setError("");
    } catch {
      setError("Could not load the history.");
    }
  };

  const restore = async (id: number) => {
    if (busy) return;
    setBusy(id);
    const result = await change("POST", `/api/ai/history/${id}/restore`);
    setBusy(0);
    if (result.ok) {
      done(result.message);
      void load();
    } else {
      setError(result.message);
    }
  };

  return (
    <details className="mt-3 text-sm" onToggle={(ev) => ev.currentTarget.open && void load()}>
      <summary className="cursor-pointer text-ink-dim">History</summary>
      {error && <p role="alert" className="mt-1 text-warn">{error}</p>}
      {rows && rows.length === 0 && <p className="mt-1 text-ink-dim">No earlier versions yet.</p>}
      <ul className="mt-2 space-y-1">
        {(rows ?? []).map((r) => (
          <li key={r.id} className="flex items-center justify-between gap-3">
            <span className="min-w-0 text-xs text-ink-dim">
              <span className="text-ink">{when(r.changed_at)}</span> ({r.source}):{" "}
              {r.models.length ? r.models.map((m) => labels[m] ?? m).join(", ") : "empty"}
            </span>
            <button type="button" className={BUTTON} disabled={busy !== 0} onClick={() => void restore(r.id)}>
              Restore
            </button>
          </li>
        ))}
      </ul>
    </details>
  );
}

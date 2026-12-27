import { useState } from "react";
import { Switch } from "../components/Switch";
import { Badge, Card, Empty, StatusChip } from "../components/ui";
import { change } from "../lib/api";
import { TOOL_LABEL, type Computer, type ComputerAction } from "../lib/computer";
import { useResource } from "../lib/resource";

const POLL_MS = 3000;
const TONE: Record<ComputerAction["status"], string> = { done: "ok", unverified: "warn", failed: "bad", refused: "dim" };

function clock(at: string): string {
  return new Date(at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

/** The switch, what is running, the last actions, what this PC can do and where files may be searched. */
export function Desktop() {
  const { data, error, reload } = useResource<Computer>("/api/computer", null, POLL_MS);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");

  const post = async (url: string, payload?: unknown) => {
    setBusy(true);
    const result = await change("POST", url, payload);
    setBusy(false);
    setSaid(result.message);
    reload();
  };

  if (!data) return <Card title="Desktop Control"><Empty>{error || "Loading…"}</Empty></Card>;
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <div className="space-y-4 lg:col-span-2">
        <Card
          title="Computer control"
          sub="Quick commands by voice, chat and Telegram"
          aside={<Switch on={data.enabled} label="Computer control" busy={busy} onFlip={() => void post("/api/computer/switch", { on: !data.enabled })} />}
        >
          <div className="flex flex-wrap items-center gap-3">
            <StatusChip tone={!data.enabled ? "bad" : data.held ? "warn" : "ok"}>
              {!data.enabled ? "Off" : data.held ? "Held" : "On"}
            </StatusChip>
            <p className="min-w-0 flex-1 text-sm text-ink-dim">
              {!data.enabled ? "Everything here is refused until you switch it on." : data.held || "Ready."}
            </p>
            <button
              type="button"
              disabled={busy}
              onClick={() => void post("/api/computer/stop")}
              className="rounded-xl border border-bad/60 bg-bad/15 px-5 py-2 text-sm font-semibold text-bad disabled:opacity-40"
            >
              Stop
            </button>
          </div>
          {(said || error) && <p role="status" className="mt-2 text-sm text-ink-dim">{said || error}</p>}
        </Card>

        <Card title="Running now">
          {data.running.length === 0 ? (
            <Empty>Nothing is running.</Empty>
          ) : (
            <ul className="space-y-1.5 text-sm">
              {data.running.map((r, i) => (
                <li key={`${r.tool}-${i}`} className="flex gap-3">
                  <span className="fx-live font-semibold text-warn">{TOOL_LABEL[r.tool] ?? r.tool}</span>
                  <span className="min-w-0 flex-1 truncate">{r.target}</span>
                  <span className="text-ink-dim">{Number.isFinite(r.seconds) ? `${r.seconds} s` : ""}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Last actions">
          {data.recent.length === 0 ? (
            <Empty>No computer action yet. Say or type “open notepad”.</Empty>
          ) : (
            <ul className="divide-y divide-white/10 text-sm">
              {data.recent.map((a) => (
                <li key={a.id} className="flex items-center gap-3 py-1.5">
                  <span className="w-16 shrink-0 tabular-nums text-ink-dim">{clock(a.at)}</span>
                  <span className="w-28 shrink-0 font-medium">{TOOL_LABEL[a.tool] ?? a.tool}</span>
                  <span className="min-w-0 flex-1 truncate" title={a.evidence}>{a.evidence}</span>
                  <span className="shrink-0 tabular-nums text-ink-dim">{Number.isFinite(a.took_ms) ? `${(a.took_ms / 1000).toFixed(1)} s` : "n/a"}</span>
                  <span className="w-20 shrink-0 text-right"><Badge tone={TONE[a.status]}>{a.status}</Badge></span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <div className="space-y-4">
        <Card title="This computer can">
          <ul className="space-y-2 text-sm">
            {data.capabilities.map((c) => (
              <li key={c.label}>
                <div className="flex items-center gap-2">
                  <span className="min-w-0 flex-1">{c.label}</span>
                  <Badge tone={c.available ? "ok" : "warn"}>{c.available ? "ready" : "not available"}</Badge>
                </div>
                {c.note && <p className="text-xs text-ink-dim">{c.note}</p>}
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-ink-dim">Typing, clicking, scripts, power and publishing are never quick commands.</p>
        </Card>

        <Card title="Folders the file finder may see" sub="Set in [access] roots; read only here">
          <ul className="space-y-1 break-all font-mono text-xs text-ink-dim">
            {data.folders.map((f) => (
              <li key={f}>{f}</li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}

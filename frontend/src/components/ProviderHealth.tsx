import { Link } from "react-router-dom";
import { ICON } from "../pages/command/parts";
import { useResource } from "../lib/resource";
import type { ProviderHealthRow } from "../lib/types";
import { Badge, Card, Empty } from "./ui";

/** HH:MM in the owner's zone. */
export function hhmm(iso: string, zone: string): string {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return "";
  return at.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: zone });
}

function Row({ p, zone }: { p: ProviderHealthRow; zone: string }) {
  const calls = p.ok + p.failed;
  const share = calls ? Math.round((p.ok / calls) * 100) : 0;
  const usable = p.usable ?? [];
  const cooling = p.cooling ?? [];
  const tone = !p.enabled ? "dim" : p.problem ? "bad" : p.failed > p.ok ? "warn" : "ok";
  const word = !p.enabled ? "off" : p.problem || (calls ? "ok" : "idle");
  return (
    <li className="py-2 text-sm" aria-label={`Provider ${p.name}`}>
      <div className="flex items-center gap-2">
        <span className="min-w-0 flex-1 truncate font-medium">{p.name}</span>
        <Badge tone={tone}>{word}</Badge>
      </div>
      <p className="mt-0.5 truncate text-xs text-ink-dim" title={usable.map((m) => m.label).join(", ")}>
        {usable.length ? `${usable.length} usable: ${usable.map((m) => m.label).join(", ")}` : "No usable model"}
      </p>
      <div className="mt-1 flex items-center gap-3 text-xs">
        <span className="text-ok">{p.ok} ok</span>
        <span className={p.failed ? "text-bad" : "text-ink-dim"}>{p.failed} failed</span>
        <span className="text-ink-dim">{p.avg_latency_ms === null ? "no answers" : `avg ${(p.avg_latency_ms / 1000).toFixed(1)}s`}</span>
        {calls > 0 && (
          <span aria-hidden className="h-1.5 flex-1 overflow-hidden rounded-full bg-bad/40">
            <span className="block h-full rounded-full bg-ok" style={{ width: `${share}%` }} />
          </span>
        )}
      </div>
      {cooling.map((c) => (
        <p key={c.ref} className="mt-1 text-xs text-warn">
          {c.label} cooling until {hhmm(c.until, zone)}
        </p>
      ))}
    </li>
  );
}

/** Each provider's last hour: usable models, calls ok and failed, latency, cooling models, key trouble. */
export function ProviderHealth({ cue, zone }: { cue: unknown; zone: string }) {
  const { data, error, loading } = useResource<{ providers?: ProviderHealthRow[] }>("/api/ai/provider-health", cue, 60_000);
  const rows = Array.isArray(data?.providers) ? data.providers : [];
  return (
    <Card
      icon={ICON.shield}
      accent="#20D98A"
      title={<Link to="/ai?tab=health" className="hover:text-cyan">Providers</Link>}
      sub="Last hour"
    >
      {error && !data && <p role="alert" className="text-sm text-warn">Provider health is not available: {error}</p>}
      {loading && !data && !error && <p className="text-sm text-ink-dim">Loading...</p>}
      {data && rows.length === 0 && <Empty action={{ label: "Add a provider", to: "/ai?tab=providers" }}>No chat provider is set up.</Empty>}
      {rows.length > 0 && (
        <ul className="divide-y divide-white/5">
          {rows.map((p) => <Row key={p.id} p={p} zone={zone} />)}
        </ul>
      )}
    </Card>
  );
}

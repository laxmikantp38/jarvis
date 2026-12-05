import { Link } from "react-router-dom";
import { Table, stamp } from "../../components/kit";
import { Badge, Empty } from "../../components/ui";
import { useZone } from "../../lib/zone";
import { useResource } from "../../lib/resource";
import type { SettingRow, SettingsSummary } from "../../lib/workTypes";
import { SystemControl } from "./SystemControl";

const show = (value: SettingRow["value"]): string => (value === null || value === "" ? "not set" : String(value));

/** Each setting with the exact place it lives, and how to change it. Nothing here edits a value. */
export function Rows({ rows }: { rows: SettingRow[] }) {
  return (
    <dl className="divide-y divide-white/5">
      {rows.map((r) => (
        <div key={r.label} className="grid gap-1 py-3 sm:grid-cols-[14rem_1fr]">
          <dt className="text-sm text-ink-dim">{r.label}</dt>
          <dd className="min-w-0">
            <p className="break-words text-sm font-semibold">{show(r.value)}</p>
            <p className="mt-0.5 text-[11px] text-ink-dim">
              {r.key !== "none" && <code className="rounded bg-white/5 px-1">{r.key}</code>}{" "}
              {r.how}
            </p>
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function Integrations({ data }: { data: SettingsSummary["integrations"] }) {
  const t = data.telegram;
  const byWorkspace = new Map<string, typeof data.social>();
  for (const a of data.social) byWorkspace.set(a.workspace_name, [...(byWorkspace.get(a.workspace_name) ?? []), a]);
  return (
    <div className="space-y-6">
      <section>
        <h3 className="flex items-center gap-2 text-sm font-semibold">
          Telegram <Badge tone={t.connected ? "ok" : "warn"}>{t.connected ? "connected" : "not connected"}</Badge>
        </h3>
        {!t.connected && t.why && <p className="mt-1 text-sm text-ink-dim">{t.why}</p>}
        <p className="mt-1 text-[11px] text-ink-dim">
          {t.keys.map((k) => <code key={k} className="mr-1 rounded bg-white/5 px-1">{k}</code>)}
          {t.how}
        </p>
      </section>
      <section>
        <h3 className="text-sm font-semibold">Delivery channels</h3>
        <p className="text-[11px] text-ink-dim">Tried in this order; the last one always works.</p>
        {data.channels.length === 0 ? (
          <Empty>No channel is configured.</Empty>
        ) : (
          <ul className="mt-1 divide-y divide-white/5">
            {data.channels.map((c) => (
              <li key={c.name} className="flex flex-wrap items-center gap-2 py-1.5 text-sm">
                <span className="w-28 capitalize">{c.name}</span>
                <Badge tone={c.reach === "reaches you" ? "ok" : "dim"}>{c.reach}</Badge>
                <span className="text-xs text-ink-dim">{c.order}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section>
        <h3 className="text-sm font-semibold">Social accounts</h3>
        {byWorkspace.size === 0 ? (
          <Empty>No social accounts are listed for any workspace.</Empty>
        ) : (
          [...byWorkspace.entries()].map(([name, accounts]) => (
            <div key={name} className="mt-2">
              <p className="label">{name}</p>
              <ul className="mt-1 divide-y divide-white/5">
                {accounts.map((a) => (
                  <li key={`${a.workspace}${a.platform}`} className="flex flex-wrap items-center gap-2 py-1.5 text-sm">
                    <span className="w-24 capitalize">{a.platform}</span>
                    <span className="min-w-0 flex-1 truncate text-ink-dim">{a.handle}</span>
                    <Badge tone={a.connected ? "ok" : "warn"}>{a.connected ? "connected" : "not connected"}</Badge>
                    {!a.connected && a.credential && <code className="text-[11px] text-ink-dim">secret {a.credential}</code>}
                  </li>
                ))}
              </ul>
            </div>
          ))
        )}
      </section>
      <p className="text-sm">
        Model provider keys are managed in the <Link className="text-cyan underline" to="/ai">AI Control Center</Link>.
      </p>
    </div>
  );
}

export function System({ data }: { data: SettingsSummary["system"] }) {
  const zone = useZone();
  const size = (bytes: number) => (bytes >= 1_048_576 ? `${(bytes / 1_048_576).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`);
  return (
    <div className="space-y-6">
      <Rows rows={data.rows} />
      <SystemControl />
      <section>
        <h3 className="text-sm font-semibold">Backups <span className="font-normal text-ink-dim">in {data.backup_folder}</span></h3>
        {data.backups.length === 0 ? (
          <Empty>No backups yet. Run python run.py --backup to make one.</Empty>
        ) : (
          <Table heads={["File", "Made", "Size"]}>
            {data.backups.map((b) => (
              <tr key={b.name}>
                <td className="px-2 py-2">{b.name}</td>
                <td className="whitespace-nowrap px-2 py-2 text-ink-dim">{stamp(b.at, zone)}</td>
                <td className="px-2 py-2 text-ink-dim">{size(b.bytes)}</td>
              </tr>
            ))}
          </Table>
        )}
      </section>
    </div>
  );
}

export function MemoryFacts() {
  const { data, error, loading } = useResource<{ facts: { key: string; value: string }[] }>("/api/settings/memory");
  if (!data) return <Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty>;
  if (!data.facts.length) return <Empty>Nothing remembered yet. Stable facts about you collect here as the assistant learns them.</Empty>;
  return (
    <Table heads={["Fact", "Value"]}>
      {data.facts.map((f) => (
        <tr key={f.key}><td className="px-2 py-2 font-semibold">{f.key}</td><td className="px-2 py-2 text-ink-dim">{f.value}</td></tr>
      ))}
    </Table>
  );
}

export function Audit() {
  const zone = useZone();
  const { data, error, loading } = useResource<{ events: { at: string; type: string; project: string; detail: string }[] }>("/api/settings/audit");
  if (!data) return <Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty>;
  return (
    <div className="space-y-3">
      <p className="text-sm text-ink-dim">
        The owner's event log: append-only, the database rejects an edit or a delete. Everything the assistant has done is in the{" "}
        <Link className="text-cyan underline" to="/approvals?tab=log">action log</Link>.
      </p>
      {!data.events.length ? (
        <Empty>No events yet. Everything the system does will be recorded here.</Empty>
      ) : (
        <Table heads={["When", "What", "Project", "Detail"]}>
          {data.events.map((e, i) => (
            <tr key={`${e.at}${i}`} className="align-top">
              <td className="whitespace-nowrap px-2 py-2">{stamp(e.at, zone)}</td>
              <td className="px-2 py-2">{e.type}</td>
              <td className="px-2 py-2 text-ink-dim">{e.project || "-"}</td>
              <td className="break-words px-2 py-2 text-ink-dim">{e.detail}</td>
            </tr>
          ))}
        </Table>
      )}
    </div>
  );
}

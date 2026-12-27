import { useState } from "react";
import { stamp } from "../../components/kit";
import { Badge, Empty } from "../../components/ui";
import { change } from "../../lib/api";
import { useResource } from "../../lib/resource";
import { useZone } from "../../lib/zone";

interface Other {
  id: string;
  name: string;
  aliases: string[];
  host: string;
  os: string;
  capabilities: string[];
  /** null: only the main computer hears from all of them. */
  online: boolean | null;
  last_seen: string | null;
  paired_at: string;
  fingerprint: string;
}

interface Done {
  at: string;
  computer: string;
  tool: string;
  status: string;
  evidence: string;
}

export interface DevicesView {
  enabled: boolean;
  role: string;
  problem: string;
  here: { name: string; aliases: string[]; host: string; os: string; capabilities: string[]; fingerprint: string };
  listener: { on: boolean; address: string; port: number };
  /** On a standby computer: the main one it is connected to. */
  main: string;
  pairing: { seconds: number; tries: number } | null;
  devices: Other[];
  recent: Done[];
}

interface Shown {
  code: string;
  address: string;
  fingerprint: string;
}

type Send = (method: "POST" | "DELETE", path: string, body?: object) => Promise<Record<string, unknown> | null>;

const FIELD = "w-full rounded-lg border border-white/10 bg-navy-800/70 px-3 py-2 text-sm";
const LINK = "text-sm font-semibold text-cyan hover:underline disabled:opacity-50";
const BUTTON = "rounded-full border border-cyan/50 bg-cyan/10 px-4 py-1.5 text-sm font-semibold text-cyan hover:bg-cyan/20 disabled:opacity-50";
const DANGER = "text-sm font-semibold text-bad hover:underline disabled:opacity-50";
const OS: Record<string, string> = { windows: "Windows", mac: "macOS", linux: "Linux" };
const TONE: Record<string, string> = { done: "ok", unverified: "warn", failed: "bad", refused: "dim" };

/** The name and the other names he may say, for this computer or another. */
function Names({ id, name, aliases, send, busy }: { id: string; name: string; aliases: string[]; send: Send; busy: boolean }) {
  const [open, setOpen] = useState(false);
  const [called, setCalled] = useState(name);
  const [others, setOthers] = useState(aliases.join(", "));
  if (!open) {
    return (
      <button type="button" className={LINK} onClick={() => { setCalled(name); setOthers(aliases.join(", ")); setOpen(true); }}>
        Change names
      </button>
    );
  }
  const save = async () => {
    const listed = others.split(",").map((a) => a.trim()).filter(Boolean);
    if (await send("POST", `/${encodeURIComponent(id)}/names`, { name: called, aliases: listed })) setOpen(false);
  };
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      <input aria-label={`Name of ${name}`} className={FIELD} maxLength={40} value={called} onChange={(e) => setCalled(e.target.value)} />
      <input aria-label={`Other names of ${name}`} className={FIELD} maxLength={200} placeholder="Other names, with commas: mac, laptop" value={others} onChange={(e) => setOthers(e.target.value)} />
      <span className="flex gap-4">
        <button type="button" className={LINK} disabled={busy} onClick={() => void save()}>Save names</button>
        <button type="button" className={LINK} onClick={() => setOpen(false)}>Cancel</button>
      </span>
    </div>
  );
}

function Also({ aliases, capabilities }: { aliases: string[]; capabilities: string[] }) {
  return (
    <p className="text-xs text-ink-dim">
      {aliases.length > 0 && <>Also called: {aliases.join(", ")}. </>}
      {capabilities.length > 0 ? `Can do: ${capabilities.join("; ")}.` : "Nothing is available on it yet."}
    </p>
  );
}

function Row({ device, send, busy, zone }: { device: Other; send: Send; busy: boolean; zone: string }) {
  const [asked, setAsked] = useState(false);
  const seen = device.last_seen ? `last seen ${stamp(device.last_seen, zone)}` : "never seen";
  return (
    <li className="space-y-2 py-4">
      <div className="flex flex-wrap items-center gap-3">
        <b className="text-base">{device.name}</b>
        {device.os && <Badge>{OS[device.os] ?? device.os}</Badge>}
        {device.online === null ? <Badge>{seen}</Badge> : <Badge tone={device.online ? "ok" : "warn"}>{device.online ? "online" : `offline, ${seen}`}</Badge>}
      </div>
      <Also aliases={device.aliases} capabilities={device.capabilities} />
      <p className="text-xs text-ink-dim">Key <code>{device.fingerprint}</code>, paired {stamp(device.paired_at, zone)}.</p>
      <Names id={device.id} name={device.name} aliases={device.aliases} send={send} busy={busy} />
      {asked ? (
        <span className="flex flex-wrap items-center gap-3 text-sm">
          {device.name} can do nothing here any more, at once.
          <button type="button" className={DANGER} disabled={busy} onClick={() => { setAsked(false); void send("DELETE", `/${encodeURIComponent(device.id)}`); }}>Yes, remove</button>
          <button type="button" className={LINK} onClick={() => setAsked(false)}>Keep</button>
        </span>
      ) : (
        <button type="button" className={`${DANGER} block`} disabled={busy} onClick={() => setAsked(true)}>Remove</button>
      )}
    </li>
  );
}

/** The main computer: a code to type on the other one, shown only while it works. */
function Add({ data, send, busy }: { data: DevicesView; send: Send; busy: boolean }) {
  const [shown, setShown] = useState<Shown | null>(null);
  const begin = async () => {
    const body = await send("POST", "/pair");
    if (body) setShown({ code: String(body.code), address: String(body.address), fingerprint: String(body.fingerprint) });
  };
  const live = shown && data.pairing;
  return (
    <section aria-label="Add a computer" className="space-y-3">
      <h3 className="text-sm font-semibold">Add a computer</h3>
      {live ? (
        <>
          <p className="text-sm text-ink-dim">On the other computer open Settings, Devices, and type these two.</p>
          <dl className="grid gap-2 text-sm sm:grid-cols-[9rem_1fr]">
            <dt>Address</dt><dd><code className="text-base">{shown.address}</code></dd>
            <dt>Code</dt><dd><code className="text-2xl font-bold tracking-widest">{shown.code.slice(0, 4)}-{shown.code.slice(4)}</code></dd>
            <dt>This key</dt><dd><code>{shown.fingerprint}</code> (the other screen must show the same)</dd>
          </dl>
          <p className="text-xs text-ink-dim">Works once, for {Math.ceil(live.seconds / 60)} more min, {live.tries} tries left.</p>
          <button type="button" className={LINK} onClick={() => { setShown(null); void send("POST", "/pair/cancel"); }}>Cancel the code</button>
        </>
      ) : (
        <button type="button" className={BUTTON} disabled={busy} onClick={() => void begin()}>Add a computer</button>
      )}
    </section>
  );
}

/** A standby computer: the address and code from the main one's screen. */
function Join({ send, busy }: { send: Send; busy: boolean }) {
  const [address, setAddress] = useState("");
  const [code, setCode] = useState("");
  const join = async () => {
    if (await send("POST", "/join", { address, code })) setCode("");
  };
  return (
    <section aria-label="Join the main computer" className="space-y-3">
      <h3 className="text-sm font-semibold">Join the main computer</h3>
      <p className="text-sm text-ink-dim">On the main computer press Add a computer, then type what it shows.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <input aria-label="Address" placeholder="100.x.y.z:8431" className={FIELD} maxLength={80} value={address} onChange={(e) => setAddress(e.target.value)} />
        <input aria-label="Code" placeholder="ABCD-2345" autoComplete="off" className={FIELD} maxLength={12} value={code} onChange={(e) => setCode(e.target.value)} />
      </div>
      <button type="button" className={BUTTON} disabled={busy || !address.trim() || !code.trim()} onClick={() => void join()}>Pair</button>
    </section>
  );
}

function status(data: DevicesView): string {
  if (data.role === "checking") return "Checking which computer is the main one.";
  if (data.role === "standby") {
    if (data.devices.length === 0) return "On standby. It is not paired with the main computer.";
    return data.main ? `On standby, connected to ${data.main}.` : "On standby, not connected to a main computer.";
  }
  if (data.listener.on) return `Main computer. The others connect to ${data.listener.address}:${data.listener.port}, over Tailscale only.`;
  return data.devices.length === 0 ? "Main computer. Nothing is paired, so nothing is listening." : "Main computer, but the others cannot connect now.";
}

/** Settings > Devices: his computers, pairing them, their names and what was done on them. */
export function Devices() {
  const zone = useZone();
  const [said, setSaid] = useState("");
  const [busy, setBusy] = useState(false);
  const { data, error, loading, reload } = useResource<DevicesView>("/api/devices", null, 3_000);

  if (!data) return <Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty>;

  const send: Send = async (method, path, body) => {
    setBusy(true);
    setSaid("");
    const answer = await change(method, `/api/devices${path}`, body ?? {});
    setBusy(false);
    setSaid(answer.message);
    reload();
    return answer.ok ? answer.body : null;
  };

  return (
    <div className="space-y-6">
      <p className="text-sm">
        Say &ldquo;open Chrome on my Mac&rdquo; and it is done and checked there. Only the quick commands travel, never files, chats, memory or passwords.
      </p>
      {!data.enabled && (
        <p className="text-sm text-warn">
          Off. Set <code>[devices] enabled = true</code> in config.toml on each computer and restart it.
        </p>
      )}
      {data.problem && <p role="alert" className="text-sm text-warn">{data.problem}</p>}
      {said && <p role="status" className="text-sm">{said}</p>}

      <section aria-label="This computer" className="space-y-2">
        <h3 className="text-sm font-semibold">This computer</h3>
        <div className="flex flex-wrap items-center gap-3">
          <b className="text-base">{data.here.name}</b>
          <Badge>{OS[data.here.os] ?? data.here.os}</Badge>
          <Badge tone={data.role === "active" ? "ok" : undefined}>{data.role === "active" ? "main" : data.role}</Badge>
        </div>
        {data.enabled && <p className="text-sm text-ink-dim">{status(data)}</p>}
        <Also aliases={data.here.aliases} capabilities={data.here.capabilities} />
        {data.here.fingerprint && <p className="text-xs text-ink-dim">Key <code>{data.here.fingerprint}</code></p>}
        {data.enabled && <Names id="here" name={data.here.name} aliases={data.here.aliases} send={send} busy={busy} />}
      </section>

      {data.enabled && (
        <>
          <section aria-label="Other computers" className="space-y-2">
            <h3 className="text-sm font-semibold">Other computers</h3>
            {data.devices.length === 0 && <p className="text-sm text-ink-dim">None are paired with this one.</p>}
            <ul className="divide-y divide-white/5">
              {data.devices.map((d) => <Row key={d.id} device={d} send={send} busy={busy} zone={zone} />)}
            </ul>
            <p className="text-xs text-ink-dim">
              A pairing is between two computers. When another one becomes the main computer, each computer that was never paired with it must be paired with it once.
            </p>
          </section>

          {data.role === "active" ? <Add data={data} send={send} busy={busy} /> : <Join send={send} busy={busy} />}

          <section aria-label="Recent work" className="space-y-2">
            <h3 className="text-sm font-semibold">{data.role === "active" ? "Done on other computers" : "Done here for the main computer"}</h3>
            {data.recent.length === 0 && <p className="text-sm text-ink-dim">Nothing yet.</p>}
            <ul className="space-y-1.5">
              {data.recent.map((r, i) => (
                <li key={`${r.at}-${i}`} className="flex flex-wrap items-center gap-2 text-sm">
                  <span className="text-xs text-ink-dim">{stamp(r.at, zone)}</span>
                  <Badge tone={TONE[r.status]}>{r.status.replace("_", " ")}</Badge>
                  <span>{r.computer}</span>
                  <span className="text-ink-dim">{r.tool}</span>
                  <span className="min-w-0 flex-1 truncate" title={r.evidence}>{r.evidence}</span>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  );
}

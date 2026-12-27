import { useState } from "react";
import { Action } from "../../components/Action";
import { Form } from "../../components/Form";
import { FIELD, Table } from "../../components/kit";
import { Badge, Card, Empty } from "../../components/ui";
import { change } from "../../lib/api";
import type { AiModel, AiRegistry } from "../../lib/types";

interface Props {
  reg: AiRegistry;
  done: (message: string) => void;
}

const price = (v: number | null) => (v === null ? "unpriced" : v === 0 ? "free" : `$${v}`);

function TimeoutForm({ m, reg, done }: { m: AiModel; reg: AiRegistry; done: (s: string) => void }) {
  const [value, setValue] = useState(m.timeout_s ? String(m.timeout_s) : "");
  if (!m.chats) return <span className="text-ink-dim">-</span>;
  return (
    <Form
      label="Save"
      className="min-w-[10rem]"
      submit={() => change("POST", "/api/ai/models/timeout", { ref: m.ref, timeout_s: value })}
      onDone={done}
    >
      <input
        className={`${FIELD} w-20`}
        type="number"
        aria-label={`${m.model_id} timeout in seconds`}
        min={reg.limits.timeout_min}
        max={reg.limits.timeout_max}
        placeholder={String(reg.limits.timeout_default)}
        value={value}
        onChange={(e) => setValue(e.target.value)}
      />
    </Form>
  );
}

function Verdict({ m }: { m: AiModel }) {
  const v = m.verified;
  if (!v) return <span className="text-xs text-ink-dim">not tested</span>;
  const part = (name: string, ok: boolean | null) =>
    ok === null ? null : <Badge key={name} tone={ok ? "ok" : "bad"}>{name} {ok ? "ok" : "failed"}</Badge>;
  const why = Object.entries(v.errors ?? {}).map(([k, text]) => `${k}: ${text}`).join(", ");
  return (
    <span className="flex flex-wrap items-center gap-1" title={why || undefined}>
      {part("chat", v.chat)}{part("tools", v.tools)}{part("vision", v.vision)}
      <span className="text-xs text-ink-dim">{(v.latency_ms / 1000).toFixed(1)} s, {v.checked_at.slice(0, 10)}</span>
    </span>
  );
}

function Row({ m, reg, providers, done }: { m: AiModel; reg: AiRegistry; providers: Record<string, string>; done: (s: string) => void }) {
  return (
    <tr className="align-top">
      <td className="px-2 py-2">{providers[m.provider] ?? m.provider}</td>
      <td className="px-2 py-2"><span className="font-medium">{m.model_id}</span>{m.label !== m.model_id && <span className="block text-xs text-ink-dim">{m.label}</span>}</td>
      <td className="px-2 py-2">{m.capabilities.join(", ")}</td>
      <td className="px-2 py-2">{price(m.price_in)}</td>
      <td className="px-2 py-2">{price(m.price_out)}</td>
      <td className="px-2 py-2"><TimeoutForm key={String(m.timeout_s)} m={m} reg={reg} done={done} /></td>
      <td className="px-2 py-2"><Badge tone={m.enabled ? "ok" : "dim"}>{m.enabled ? "on" : "off"}</Badge>{m.retired && <Badge tone="bad">Retired by the provider</Badge>}</td>
      <td className="px-2 py-2"><Verdict m={m} /></td>
      <td className="px-2 py-2">
        <div className="flex items-start gap-2">
          {m.chats && <Action label="Test" run={() => change("POST", "/api/ai/models/test", { ref: m.ref })} done={done} />}
          <Action
            label={m.enabled ? "Disable" : "Enable"}
            run={() => change("POST", "/api/ai/models/enabled", { ref: m.ref, enabled: !m.enabled })}
            done={done}
          />
          <Action
            label="Remove"
            confirm={`Remove ${m.model_id} from the registry?`}
            run={() => change("DELETE", `/api/ai/models?ref=${encodeURIComponent(m.ref)}`)}
            done={done}
          />
        </div>
      </td>
    </tr>
  );
}

function AddModel({ reg, done }: Props) {
  const [picked, setProvider] = useState(reg.providers[0]?.id ?? "");
  // The list can change under an open form (a provider removed): never send a stale id.
  const provider = reg.providers.some((p) => p.id === picked) ? picked : (reg.providers[0]?.id ?? "");
  const [modelId, setModelId] = useState("");
  const [label, setLabel] = useState("");
  const [priceIn, setPriceIn] = useState("");
  const [priceOut, setPriceOut] = useState("");
  const [timeout, setTimeoutS] = useState("");
  const [caps, setCaps] = useState<string[]>([]);
  const found = reg.suggestions[provider] ?? [];
  const clear = () => { setModelId(""); setLabel(""); setPriceIn(""); setPriceOut(""); setTimeoutS(""); setCaps([]); };
  const toggle = (c: string) => setCaps((now) => (now.includes(c) ? now.filter((x) => x !== c) : [...now, c]));
  return (
    <Card accent="#00BFFF" title="Add a model">
      <Form
        label="Add model"
        reset={clear}
        onDone={done}
        submit={() =>
          change("POST", "/api/ai/models", {
            provider, model_id: modelId, label, capabilities: caps,
            price_in: priceIn, price_out: priceOut, timeout_s: timeout,
          })
        }
      >
        <select className={FIELD} aria-label="Provider" value={provider} onChange={(e) => setProvider(e.target.value)}>
          {reg.providers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        <input className={`${FIELD} min-w-[14rem] flex-1`} aria-label="Model id" list="found-models" placeholder="model id"
          value={modelId} onChange={(e) => setModelId(e.target.value)} />
        <datalist id="found-models">{found.map((id) => <option key={id} value={id} />)}</datalist>
        <input className={FIELD} aria-label="Label" placeholder="label (optional)" value={label} onChange={(e) => setLabel(e.target.value)} />
        <input className={`${FIELD} w-32`} aria-label="USD in per 1M" placeholder="USD in / 1M" value={priceIn} onChange={(e) => setPriceIn(e.target.value)} />
        <input className={`${FIELD} w-32`} aria-label="USD out per 1M" placeholder="USD out / 1M" value={priceOut} onChange={(e) => setPriceOut(e.target.value)} />
        <input className={`${FIELD} w-36`} aria-label="Timeout in seconds" placeholder={`timeout s (${reg.limits.timeout_default})`} value={timeout} onChange={(e) => setTimeoutS(e.target.value)} />
        <fieldset className="flex flex-wrap items-center gap-3">
          <legend className="sr-only">Capabilities</legend>
          {reg.capabilities.map((c) => (
            <label key={c} className="flex items-center gap-1 text-sm text-ink-dim">
              <input type="checkbox" checked={caps.includes(c)} onChange={() => toggle(c)} /> {c}
            </label>
          ))}
        </fieldset>
      </Form>
      <p className="mt-2 text-xs text-ink-dim">
        {found.length
          ? `${found.length} model ids from the last connection test are offered as you type.`
          : "Run Test connection on a provider to fill the model id suggestions."}
      </p>
    </Card>
  );
}

export function Models({ reg, done }: Props) {
  const providers = Object.fromEntries(reg.providers.map((p) => [p.id, p.name]));
  return (
    <div className="space-y-4">
      <Card accent="#00BFFF" title="Registered models">
        {reg.models.length ? (
          <Table heads={["Provider", "Model", "Capabilities", "In / 1M", "Out / 1M", "Timeout (s)", "State", "Last test", ""]}>
            {reg.models.map((m) => <Row key={m.ref} m={m} reg={reg} providers={providers} done={done} />)}
          </Table>
        ) : (
          <Empty>No models. Add one below.</Empty>
        )}
      </Card>
      <AddModel reg={reg} done={done} />
    </div>
  );
}

import { useState } from "react";
import { Action } from "../../components/Action";
import { Form } from "../../components/Form";
import { FIELD } from "../../components/kit";
import { Badge, Card, Empty } from "../../components/ui";
import { change } from "../../lib/api";
import type { AiProvider, AiRegistry } from "../../lib/types";

const KEY_BADGE = { stored: ["ok", "key stored"], env: ["cyan", "key from env"], missing: ["warn", "key missing"] } as const;
const OPENAI_LIKE = "openai-compatible";

interface Props {
  reg: AiRegistry;
  done: (message: string) => void;
}

function ProviderCard({ p, done }: { p: AiProvider; done: (m: string) => void }) {
  const [name, setName] = useState(p.name);
  const [url, setUrl] = useState(p.base_url);
  const [enabled, setEnabled] = useState(p.enabled);
  const [key, setKey] = useState("");
  const [tested, setTested] = useState<{ ok: boolean; text: string } | null>(null);
  const base = `/api/ai/providers/${encodeURIComponent(p.id)}`;
  const [tone, word] = KEY_BADGE[p.key];
  const fromEnv = p.key === "env";
  const envWhy = `The key comes from the environment variable ${p.env_var}; change it there.`;

  return (
    <Card accent="#00BFFF" title={`${p.name} · ${p.kind}`} aside={<Badge tone={tone}>{word}</Badge>}>
      <div className="space-y-3">
        <Form
          label="Save"
          submit={() => change("POST", base, { name, base_url: url, enabled })}
          onDone={done}
        >
          <input className={FIELD} aria-label={`${p.name} name`} value={name} onChange={(e) => setName(e.target.value)} />
          {p.kind === OPENAI_LIKE && (
            <input className={`${FIELD} min-w-[16rem] flex-1`} aria-label={`${p.name} base URL`} placeholder="https://.../v1"
              value={url} onChange={(e) => setUrl(e.target.value)} />
          )}
          <label className="flex items-center gap-1.5 text-sm text-ink-dim">
            <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} /> enabled
          </label>
        </Form>
        <p className="text-xs text-ink-dim">Key name: <code>{p.secret_name}</code></p>
        {fromEnv ? (
          <p className="text-sm text-cyan">Key from environment variable {p.env_var}. Change it there; storing or forgetting is off.</p>
        ) : (
          <Form
            label="Store key"
            submit={() => change("POST", `${base}/key`, { key })}
            reset={() => setKey("")}
            onDone={done}
          >
            <input
              className={`${FIELD} min-w-[16rem] flex-1`}
              type="password"
              autoComplete="off"
              aria-label={`${p.name} key (write-only)`}
              placeholder="paste a key (write-only)"
              value={key}
              onChange={(e) => setKey(e.target.value)}
            />
          </Form>
        )}
        <div className="flex flex-wrap items-start gap-2">
          <Action
            label="Test connection"
            done={() => undefined}
            run={async () => {
              const r = await change("POST", `${base}/test`);
              setTested({ ok: r.ok && r.body.connected === true, text: r.message });
              done("");
              return { ...r, ok: true };
            }}
          />
          <Action
            label="Forget key"
            disabled={fromEnv}
            why={envWhy}
            confirm={`Forget the stored key for ${p.name}?`}
            run={() => change("DELETE", `${base}/key`)}
            done={done}
          />
          <Action
            label="Remove provider"
            confirm={`Remove ${p.name} and its models? The key stays in the keychain.`}
            run={() => change("DELETE", base)}
            done={done}
          />
        </div>
        {tested && (
          <p role="status" className={`text-sm ${tested.ok ? "text-ok" : "text-bad"}`}>{tested.text}</p>
        )}
      </div>
    </Card>
  );
}

function AddProvider({ reg, done }: Props) {
  const [name, setName] = useState("");
  const [kind, setKind] = useState(reg.kinds[0] ?? OPENAI_LIKE);
  const [url, setUrl] = useState("");
  const [secret, setSecret] = useState("");
  const [key, setKey] = useState("");
  const clear = () => { setName(""); setUrl(""); setSecret(""); setKey(""); };
  return (
    <Card accent="#00BFFF" title="Add a provider">
      <Form
        label="Add provider"
        submit={() => change("POST", "/api/ai/providers", { name, kind, base_url: url, secret_name: secret, key })}
        reset={clear}
        onDone={done}
      >
        <input className={FIELD} aria-label="Provider name" placeholder="name, e.g. OpenRouter" value={name} onChange={(e) => setName(e.target.value)} />
        <select className={FIELD} aria-label="Provider kind" value={kind} onChange={(e) => setKind(e.target.value)}>
          {reg.kinds.map((k) => <option key={k} value={k}>{k}</option>)}
        </select>
        {kind === OPENAI_LIKE && (
          <input className={`${FIELD} min-w-[16rem] flex-1`} aria-label="Base URL" placeholder="base URL (openai-compatible only)"
            value={url} onChange={(e) => setUrl(e.target.value)} />
        )}
        <input className={FIELD} aria-label="Key name" placeholder="key name (optional)" value={secret} onChange={(e) => setSecret(e.target.value)} />
        <input className={FIELD} type="password" autoComplete="off" aria-label="Key (optional)" placeholder="key (optional)" value={key} onChange={(e) => setKey(e.target.value)} />
      </Form>
    </Card>
  );
}

export function Providers({ reg, done }: Props) {
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      {reg.providers.length ? (
        reg.providers.map((p) => (
          // Keyed on what the server holds so the fields reset after a saved change.
          <ProviderCard key={`${p.id}|${p.name}|${p.base_url}|${p.enabled}`} p={p} done={done} />
        ))
      ) : (
        <Card accent="#00BFFF" title="Providers"><Empty>No providers. Add one.</Empty></Card>
      )}
      <AddProvider reg={reg} done={done} />
    </div>
  );
}

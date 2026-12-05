import { useState } from "react";
import { Form } from "../../components/Form";
import { BUTTON, FIELD } from "../../components/kit";
import { Face, usePhotos } from "../../components/Face";
import { Card } from "../../components/ui";
import { change } from "../../lib/api";
import type { AiEmployee, AiModel, AiRegistry } from "../../lib/types";
import { ListHistory } from "./ListHistory";

interface Props {
  reg: AiRegistry;
  done: (message: string) => void;
}

function Employee({ e, reg, done, photo }: { e: AiEmployee; reg: AiRegistry; done: (s: string) => void; photo?: string }) {
  const limit = reg.limits.max_models;
  // A stored list longer than the limit is shown in full, never cut without being seen.
  const slots = Math.max(limit, e.models.length);
  const [picked, setPicked] = useState<string[]>(() => Array.from({ length: slots }, (_, i) => e.models[i] ?? ""));
  const names = Object.fromEntries(reg.providers.map((p) => [p.id, p]));
  const everything = Object.fromEntries(reg.models.map((m) => [m.ref, m]));
  // A model already on the list stays selectable even if it was switched off since.
  const needsSight = e.key === "task:vision";
  const offered: AiModel[] = reg.models.filter(
    (m) => m.chats && (!needsSight || m.capabilities.includes("vision")) && (m.enabled || e.models.includes(m.ref)),
  );
  const off = (m: AiModel) => !m.enabled || names[m.provider]?.enabled === false;
  const label = (ref: string) =>
    everything[ref] ? `${ref} (not a chat model)` : `${ref} (removed from the registry)`;
  const save = async () => {
    const kept = picked.filter(Boolean);
    const dropped = e.models.length - kept.length;
    if (dropped > 0 && !window.confirm(`Saving ${kept.length} model${kept.length === 1 ? "" : "s"} drops ${dropped} from the current list. Save anyway?`)) {
      return { ok: false, message: "Not saved.", body: {} };
    }
    return change("POST", `/api/ai/employees/${encodeURIComponent(e.key)}`, { models: kept });
  };
  const set = (slot: number, ref: string) => setPicked((now) => now.map((v, i) => (i === slot ? ref : v)));

  return (
    <Card accent="#895CFF" title={<span className="flex items-center gap-3"><Face who={{ key: e.key, name: e.name, initials: e.name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase(), colour: "" }} photo={photo} size="lg" />{`${e.name} · ${e.title}`}</span>}>
      <Form
        label="Save list"
        className="space-y-2"
        submit={save}
        onDone={done}
      >
        <div className="grid w-full gap-2 sm:grid-cols-2">
          {picked.map((value, slot) => (
            <label key={slot} className="flex flex-col gap-1 text-xs text-ink-dim">
              {slot === 0 ? "primary" : `fallback ${slot}`}{slot >= limit ? " (over the limit)" : ""}
              <select className={FIELD} value={value} onChange={(ev) => set(slot, ev.target.value)}>
                <option value="">-</option>
                {offered.map((m) => (
                  <option key={m.ref} value={m.ref}>
                    {names[m.provider]?.name ?? m.provider} / {m.model_id}{off(m) ? " (disabled)" : ""}
                  </option>
                ))}
                {value && !offered.some((m) => m.ref === value) && <option value={value}>{label(value)}</option>}
              </select>
            </label>
          ))}
        </div>
      </Form>
      {e.override && <OverrideChip e={e} reg={reg} done={done} />}
      {!e.usable && <p className="mt-2 text-sm text-warn">No usable model on the list: {e.key === "default" ? "falls back to the global model setting" : e.key === "task:vision" ? "images are left out of the turn" : e.key === "task:verify" ? "answers are not checked" : e.key === "task:quick" ? "simple messages go to the employee's own list" : "uses the default list, then the global model setting"}.</p>}
      <ListHistory member={e.key} reg={reg} done={done} />
    </Card>
  );
}

function OverrideChip({ e, reg, done }: { e: AiEmployee; reg: AiRegistry; done: (s: string) => void }) {
  const [busy, setBusy] = useState(false);
  const held = e.override;
  if (!held) return null;
  const model = reg.models.find((m) => m.ref === held.model);
  const until = new Date(held.expires_at).toLocaleString("en-IN", { weekday: "short", hour: "2-digit", minute: "2-digit" });
  const clear = async () => {
    if (busy) return;
    setBusy(true);
    const result = await change("DELETE", `/api/ai/overrides/${encodeURIComponent(e.key)}`);
    setBusy(false);
    done(result.message);
  };
  return (
    <p className="mt-2 flex flex-wrap items-center gap-2 text-sm">
      <span className="rounded-full border border-warn/60 bg-warn/15 px-3 py-0.5 text-warn">
        Override: {model?.label || held.model} until {until}
      </span>
      <button type="button" className={BUTTON} disabled={busy} onClick={() => void clear()}>
        Clear override
      </button>
    </p>
  );
}

export function AgentModels({ reg, done }: Props) {
  const photos = usePhotos();
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      {[...reg.shared_lists, ...reg.employees].map((e) => (
        <Employee key={`${e.key}|${e.models.join(",")}`} e={e} reg={reg} done={done} photo={photos.get(e.key)} />
      ))}
    </div>
  );
}

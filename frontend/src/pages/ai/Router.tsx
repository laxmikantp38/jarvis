import { useState } from "react";
import { FIELD } from "../../components/kit";
import { Face, usePhotos } from "../../components/Face";
import { ICON } from "../command/parts";
import { Card, Empty, StatusChip } from "../../components/ui";
import { change } from "../../lib/api";
import { useLive } from "../../lib/live";
import type { AiEmployee, AiModel, AiProvider, AiRegistry } from "../../lib/types";

const modelName = (reg: AiRegistry, ref: string) =>
  reg.models.find((m) => m.ref === ref)?.label || ref.split(":").slice(1).join(":") || ref;
const providerOf = (reg: AiRegistry, ref: string): AiProvider | undefined =>
  reg.providers.find((p) => p.id === ref.split(":")[0]);

/** The provider most employees lead with; the first enabled one when nobody has a model yet. */
function primaryProvider(reg: AiRegistry): AiProvider | undefined {
  const votes = new Map<string, number>();
  for (const e of reg.employees) {
    const p = e.models[0] ? providerOf(reg, e.models[0]) : undefined;
    if (p) votes.set(p.id, (votes.get(p.id) ?? 0) + 1);
  }
  const top = [...votes.entries()].sort((a, b) => b[1] - a[1])[0]?.[0];
  return reg.providers.find((p) => p.id === top) ?? reg.providers.find((p) => p.enabled);
}

const connected = (p: AiProvider) => p.enabled && (p.key === "stored" || p.key === "env");

function ProviderList({ reg, primary }: { reg: AiRegistry; primary?: AiProvider }) {
  const ordered = [...reg.providers].sort((x, y) => Number(y.id === primary?.id) - Number(x.id === primary?.id));
  return (
    <ul className="space-y-3" aria-label="Model providers">
      {ordered.map((p) => {
        const lead = p.id === primary?.id;
        return (
          <li key={p.id} className={`glass flex items-center gap-4 px-4 py-3.5 ${lead ? "glass-ok" : ""}`} style={lead ? { borderColor: "#20D98A", background: "linear-gradient(165deg, #20D98A4d, #20D98A14 65%, transparent), #0a1a2e", boxShadow: "0 0 22px #20D98A66, inset 0 0 26px #20D98A26" } : { background: "linear-gradient(165deg, #00BFFF1f, #0a1a2e 70%)" }}>
            <span aria-hidden className={`grid h-12 w-12 shrink-0 place-items-center rounded-xl font-display text-xl font-black ${lead ? "bg-[#76B900] text-navy-950" : "bg-white/10 text-ink"}`}>
              {p.name[0]?.toUpperCase()}
            </span>
            <span className="min-w-0">
              <span className="block truncate font-semibold">{p.name}{lead ? " (Primary)" : ""}</span>
              <span className={`block text-xs font-semibold ${connected(p) ? "text-ok" : "text-warn"}`}>
                {connected(p) ? "Connected" : p.enabled ? "Key missing" : "Off"}
              </span>
            </span>
          </li>
        );
      })}
    </ul>
  );
}

function PrimaryConfiguration({ reg, primary, done, looks }: {
  reg: AiRegistry; primary?: AiProvider; done: (m: string) => void; looks: Record<string, { colour: string; initials: string }>;
}) {
  const photos = usePhotos();
  const chief = reg.employees[0];
  const [error, setError] = useState("");
  const offered = reg.models.filter((m) => m.chats && m.enabled);
  const lead = chief?.models[0] ?? "";
  const setDefault = async (ref: string) => {
    if (!chief) return;
    setError("");
    const r = await change("POST", `/api/ai/employees/${encodeURIComponent(chief.key)}`, { models: [ref, ...chief.models.filter((m) => m !== ref)] });
    if (r.ok) done(r.message);
    else setError(r.message);
  };
  return (
    <Card icon={ICON.chip} accent="#20D98A" title="Primary Configuration" sub="Default model and who uses what">
      {!primary ? (
        <Empty>No provider yet. Add one under Keys &amp; Providers.</Empty>
      ) : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-4">
            <span className="flex items-center gap-2 font-display text-4xl font-black tracking-tight">
              <span aria-hidden className="grid h-10 w-10 place-items-center rounded-md bg-[#76B900] text-navy-950">
                <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="3">
                  <path d="M3 12c3-6 15-6 18 0-3 6-15 6-18 0z" /><circle cx="12" cy="12" r="2.5" fill="currentColor" />
                </svg>
              </span>
              {primary.name}
            </span>
            <StatusChip tone={connected(primary) ? "ok" : "warn"}>{connected(primary) ? "Connected" : "Key missing"}</StatusChip>
            <span className="text-sm font-semibold text-ok">{connected(primary) ? "Healthy" : ""}</span>
          </div>
          <label className="grid items-center gap-2 sm:grid-cols-[9rem_1fr]">
            <span className="text-sm font-semibold">Default Model</span>
            <select className={`${FIELD} w-full`} aria-label="Default model" value={lead} onChange={(e) => void setDefault(e.target.value)}>
              {!lead && <option value="">None set</option>}
              {offered.map((m) => <option key={m.ref} value={m.ref}>{m.label || m.model_id}</option>)}
              {lead && !offered.some((m) => m.ref === lead) && <option value={lead}>{modelName(reg, lead)}</option>}
            </select>
          </label>
          {error && <p role="alert" className="text-xs text-bad">{error}</p>}
          <div>
            <h3 className="mb-1 font-display text-[15px] font-bold">Agent Model Assignment</h3>
            {reg.employees.length ? (
              <ul className="divide-y divide-white/5">
                {reg.employees.map((e) => (
                  <Assignment key={`${e.key}|${e.models.join(",")}`} e={e} reg={reg} done={done} look={looks[e.key]} photos={photos} />
                ))}
              </ul>
            ) : <Empty>No employees.</Empty>}
            <p className="mt-2 text-[11px] text-ink-dim">Picks the first model; the rest of the list stays as fallbacks. Full lists are under Agent Config.</p>
          </div>
        </div>
      )}
    </Card>
  );
}

function Assignment({ e, reg, done, look, photos }: {
  photos: Map<string, string>; e: AiEmployee; reg: AiRegistry; done: (m: string) => void; look?: { colour: string; initials: string };
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const offered: AiModel[] = reg.models.filter((m) => m.chats && (m.enabled || e.models.includes(m.ref)));
  const lead = e.models[0] ?? "";
  const initials = look?.initials ?? e.name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
  const pick = async (ref: string) => {
    setBusy(true);
    setError("");
    // The chosen model leads; the rest of the list keeps its order as fallbacks.
    const models = ref ? [ref, ...e.models.filter((m) => m !== ref)] : e.models.slice(1);
    const r = await change("POST", `/api/ai/employees/${encodeURIComponent(e.key)}`, { models });
    setBusy(false);
    if (r.ok) done(r.message);
    else setError(r.message);
  };
  return (
    <li className="grid grid-cols-[auto_1fr_minmax(0,clamp(13rem,18vw,24rem))] items-center gap-3 py-2">
      <Face who={{ key: e.key, name: e.name, initials, colour: look?.colour ?? "" }} photo={photos.get(e.key)} size="md" />
      <span className="min-w-0">
        <span className="block truncate text-sm font-semibold">{e.name}</span>
        <span className="block truncate text-[11px] text-ink-dim">{e.title}</span>
      </span>
      <span className="flex flex-col">
        <select
          className={`${FIELD} w-full`}
          aria-label={`${e.name} primary model`}
          value={lead}
          disabled={busy}
          onChange={(ev) => void pick(ev.target.value)}
        >
          {!lead && <option value="">-</option>}
          {offered.map((m) => <option key={m.ref} value={m.ref}>{m.label || m.model_id}</option>)}
          {lead && !offered.some((m) => m.ref === lead) && <option value={lead}>{modelName(reg, lead)}</option>}
        </select>
        {error && <span role="alert" className="mt-1 text-xs text-bad">{error}</span>}
      </span>
    </li>
  );
}

/** Board 01's first tab: the provider list on the left, the primary configuration on the right. */
export function Router({ reg, done }: { reg: AiRegistry; done: (m: string) => void }) {
  const { overview } = useLive();
  const looks = Object.fromEntries((overview?.team ?? []).map((m) => [m.key, { colour: m.colour, initials: m.initials }]));
  const primary = primaryProvider(reg);
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,2.2fr)]">
      <ProviderList reg={reg} primary={primary} />
      <PrimaryConfiguration reg={reg} primary={primary} done={done} looks={looks} />
    </div>
  );
}

import { useCallback, useEffect, useState } from "react";
import { PICK_HOURS, clearPickedModel, getJson, pickModel } from "../lib/api";
import type { AiModel, AiRegistry } from "../lib/types";
import { hhmm } from "./ProviderHealth";

const AUTO = "auto";

const nameOf = (m: AiModel | undefined, ref: string) => (m ? m.label || m.model_id : ref);

/**
 * The model the picked member is on, and a way to change it for two hours. Choosing a model
 * sets a temporary override (the saved list stays as it is); "Auto" clears it.
 */
export function ModelPicker({ member, zone }: { member: string; zone?: string }) {
  const [reg, setReg] = useState<AiRegistry | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const next = await getJson<AiRegistry>("/api/ai");
      setReg(next);
      return next;
    } catch {
      return null; // the picker simply stays hidden; chat itself still works
    }
  }, []);

  useEffect(() => {
    setError("");
    void load();
  }, [load, member]);

  const employee = Array.isArray(reg?.employees) ? reg.employees.find((e) => e.key === member) : undefined;
  if (!reg || !employee) return null;

  const providers = new Map((reg.providers ?? []).map((p) => [p.id, p]));
  const models = new Map((reg.models ?? []).map((m) => [m.ref, m]));
  const usable = (reg.models ?? []).filter((m) => {
    const p = providers.get(m.provider);
    return m.chats && m.enabled && p !== undefined && p.enabled && p.key !== "missing";
  });
  const held = employee.override && Date.parse(employee.override.expires_at) > Date.now() ? employee.override : null;
  const shared = (reg.shared_lists ?? []).find((l) => l.key === "default")?.models ?? [];
  const saved = employee.models[0] ?? shared[0] ?? "";
  const inUse = held?.model ?? saved;

  const choose = async (value: string) => {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      if (value === AUTO) {
        const result = await clearPickedModel(member);
        if (!result.ok) setError(result.message);
        await load();
        return;
      }
      let said = "";
      try {
        said = await pickModel(member, value);
      } catch (failure) {
        said = failure instanceof Error ? failure.message : "";
      }
      const next = await load();
      const now = next?.employees?.find((e) => e.key === member)?.override;
      if (!now || now.model !== value) setError(said || "The model could not be switched.");
    } finally {
      setBusy(false);
    }
  };

  const label = (m: AiModel) => `${providers.get(m.provider)?.name ?? m.provider} / ${nameOf(m, m.ref)}`;
  return (
    <span className="flex min-w-0 items-center gap-1.5">
      <select
        aria-label={`Model for ${employee.name}`}
        title={inUse ? `In use: ${nameOf(models.get(inUse), inUse)}` : "In use: the global model"}
        className="max-w-[9.5rem] truncate rounded-lg border border-white/10 bg-[#0b1a2e] px-1.5 py-1 text-[11px] text-ink-dim hover:text-ink focus:border-cyan/60 focus:outline-none"
        value={held ? held.model : AUTO}
        disabled={busy}
        onChange={(e) => void choose(e.target.value)}
      >
        <option value={AUTO}>Auto{saved ? ` (${nameOf(models.get(saved), saved)})` : ""}</option>
        {usable.map((m) => (
          <option key={m.ref} value={m.ref}>
            {label(m)} · for {PICK_HOURS}h
          </option>
        ))}
        {held && !usable.some((m) => m.ref === held.model) && <option value={held.model}>{nameOf(models.get(held.model), held.model)}</option>}
      </select>
      {held && (
        <span
          role="status"
          className="shrink-0 rounded-full border border-warn/60 bg-warn/15 px-2 py-0.5 text-[10px] text-warn"
          title={`${nameOf(models.get(held.model), held.model)} first until ${hhmm(held.expires_at, zone ?? Intl.DateTimeFormat().resolvedOptions().timeZone)}`}
        >
          until {hhmm(held.expires_at, zone ?? Intl.DateTimeFormat().resolvedOptions().timeZone)}
        </span>
      )}
      {error && (
        <span role="alert" className="max-w-[10rem] truncate text-[10px] text-bad" title={error}>
          {error}
        </span>
      )}
    </span>
  );
}

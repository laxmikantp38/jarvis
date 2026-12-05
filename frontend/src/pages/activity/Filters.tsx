import { useEffect, useState } from "react";
import { BUTTON, FIELD } from "../../components/kit";
import type { ActivityFilters, ActivityOptions } from "../../lib/activityTypes";
import { NO_FILTERS } from "../../lib/activityTypes";
import { MODULE_WORD, STATUS_WORD } from "./parts";

function Pick({ label, value, onChange, options }: {
  label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[];
}) {
  return (
    <label className="flex flex-col gap-1 text-xs text-ink-dim">
      {label}
      <select aria-label={`Filter by ${label.toLowerCase()}`} className={FIELD} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">All</option>
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </label>
  );
}

/** Search and the filters across the top. Selects apply at once; the search on Enter. */
export function Filters({ value, options, workspaces, onChange }: {
  value: ActivityFilters;
  options: ActivityOptions | undefined;
  workspaces: { key: string; name: string }[];
  onChange: (next: ActivityFilters) => void;
}) {
  const [text, setText] = useState(value.q);
  useEffect(() => setText(value.q), [value.q]);
  const set = (key: keyof ActivityFilters) => (v: string) => onChange({ ...value, [key]: v });
  const busy = Object.values(value).some(Boolean);
  return (
    <form
      role="search"
      aria-label="Filter activity"
      className="glass flex flex-wrap items-end gap-3 px-4 py-3"
      onSubmit={(e) => { e.preventDefault(); onChange({ ...value, q: text }); }}
    >
      <label className="flex min-w-[14rem] flex-1 flex-col gap-1 text-xs text-ink-dim">
        Search
        <input
          aria-label="Search commands and tasks"
          className={FIELD}
          placeholder="A command or task title, then Enter"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      </label>
      <Pick label="Employee" value={value.member} onChange={set("member")} options={(options?.members ?? []).map((m) => ({ value: m.key, label: m.name }))} />
      <Pick label="Workspace" value={value.project} onChange={set("project")} options={workspaces.map((w) => ({ value: w.key, label: w.name }))} />
      <Pick label="Module" value={value.module} onChange={set("module")} options={(options?.modules ?? []).map((m) => ({ value: m, label: MODULE_WORD[m] ?? m }))} />
      <Pick label="Provider" value={value.provider} onChange={set("provider")} options={(options?.providers ?? []).map((p) => ({ value: p.id, label: p.name }))} />
      <Pick label="Status" value={value.status} onChange={set("status")} options={(options?.statuses ?? []).map((s) => ({ value: s, label: STATUS_WORD[s] ?? s }))} />
      <label className="flex flex-col gap-1 text-xs text-ink-dim">
        Since
        <input aria-label="Since" type="date" className={FIELD} value={value.since} onChange={(e) => set("since")(e.target.value)} />
      </label>
      <button type="submit" className={BUTTON}>Search</button>
      <button type="button" className={BUTTON} disabled={!busy} onClick={() => { setText(""); onChange(NO_FILTERS); }}>Clear</button>
    </form>
  );
}

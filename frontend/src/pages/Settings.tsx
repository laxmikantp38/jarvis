import { Link, useSearchParams } from "react-router-dom";
import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { Switch } from "../components/Switch";
import { Card, Empty, StatusChip } from "../components/ui";
import { useResource } from "../lib/resource";
import type { SettingRow, SettingsSummary } from "../lib/workTypes";
import { People } from "./settings/People";
import { Audit, Integrations, MemoryFacts, Rows, System } from "./settings/Sections";
import { Companion } from "./settings/Companion";
import { Devices } from "./settings/Devices";
import { Voice } from "./settings/Voice";

const SECTIONS = [
  ["general", "General", "Profile, timezone, language"],
  ["voice", "Voice", "Microphone, wake word"],
  ["companion", "Mona", "Her manner, greetings, voice"],
  ["people", "People and voices", "Who is recognised, consent, delete"],
  ["devices", "Devices", "Your other computers, pairing, names"],
  ["integrations", "Integrations", "GitHub, Telegram, APIs"],
  ["notifications", "Notifications", "In-app, email, Telegram"],
  ["ai", "AI & Models", "Providers, NVIDIA, budget"],
  ["security", "Security", "Access, roles, approvals"],
  ["appearance", "Appearance", "Theme, 3D, animations"],
  ["system", "System", "Startup, logs, maintenance"],
  ["memory", "Memory", "What the assistant remembers"],
  ["audit", "Audit", "The owner's event log"],
] as const;
type Section = (typeof SECTIONS)[number][0];

const ICONS: Record<Section, string> = {
  companion: "M12 20l-7-7a4.5 4.5 0 016-6l1 1 1-1a4.5 4.5 0 016 6z",
  general: "M12 15a3 3 0 100-6 3 3 0 000 6zM19 12l2-1-1-3-2 .5-1.5-1.5.5-2-3-1-1 2h-2l-1-2-3 1 .5 2L6 8.5 4 8l-1 3 2 1v2l-2 1 1 3 2-.5 1.5 1.5-.5 2 3 1 1-2h2l1 2 3-1-.5-2 1.5-1.5 2 .5 1-3-2-1z",
  voice: "M12 3a3 3 0 013 3v6a3 3 0 01-6 0V6a3 3 0 013-3zM5 11a7 7 0 0014 0M12 18v3",
  people: "M9 11a3 3 0 100-6 3 3 0 000 6zM3 19a6 6 0 0112 0M16 8v4M19 6v8M22 9v2",
  devices: "M3 5h12v9H3zM7 18h4M9 14v4M17 9h4v10h-4z",
  integrations: "M9 7V3M15 7V3M7 7h10v5a5 5 0 01-10 0zM12 17v4",
  notifications: "M6 17V11a6 6 0 1112 0v6l2 2H4zM10 21h4",
  security: "M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6zM9 12l2 2 4-4",
  ai: "M12 3v4M12 17v4M3 12h4M17 12h4M7 7l10 10M17 7L7 17",
  appearance: "M12 3a9 9 0 100 18c1.5 0 2-1 1.5-2s0-2 1.5-2h2a3 3 0 003-3c0-5-4-9-8-9z",
  system: "M4 5h16v10H4zM8 19h8M12 15v4",
  memory: "M5 4h14v16H5zM9 8h6M9 12h6M9 16h3",
  audit: "M6 3h9l4 4v14H6zM9 12h7M9 16h7",
};

const TONES: Record<Section, string> = { companion: "#FF8FC8", general: "#00BFFF", voice: "#20D98A", people: "#00BFFF", devices: "#895CFF", integrations: "#895CFF", notifications: "#FFB547", ai: "#20D98A", security: "#FF4D7A", appearance: "#895CFF", system: "#00BFFF", memory: "#20D98A", audit: "#FFB547" };

const find = (rows: SettingRow[], label: string) => rows.find((r) => r.label === label);
const text = (r?: SettingRow) => (r && r.value !== null && r.value !== "" ? String(r.value) : "not set");

/** A read-only form row: the label, the live value in a field, and the exact key that holds it. */
function Field({ label, row }: { label: string; row?: SettingRow }) {
  return (
    <div className="grid items-center gap-1 py-2.5 sm:grid-cols-[13rem_1fr]">
      <span className="text-sm font-medium">{label}</span>
      <span className="min-w-0">
        <span className="block rounded-lg border border-white/10 bg-navy-800/70 px-3 py-2 text-sm">{text(row)}</span>
        {row && <span className="mt-1 block text-[11px] text-ink-dim">{row.key !== "none" && <code className="rounded bg-white/5 px-1">{row.key}</code>} {row.how}</span>}
      </span>
    </div>
  );
}

function Toggle({ label, on, hint }: { label: string; on: boolean; hint: string }) {
  return (
    <div className="flex items-center justify-between gap-4 py-2.5">
      <span>
        <span className="block text-sm font-medium">{label}</span>
        <span className="block text-[11px] text-ink-dim">{hint}</span>
      </span>
      <Switch on={on} label={label} />
    </div>
  );
}

function General({ data }: { data: SettingsSummary }) {
  const login = find(data.system.rows, "Start at login");
  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
      <div className="space-y-1">
        <div className="divide-y divide-white/5">
          <Field label="Assistant name" row={find(data.general, "Assistant name")} />
          <Field label="Owner name" row={find(data.general, "Owner name")} />
          <Field label="Default timezone" row={find(data.general, "Timezone")} />
          {data.general.filter((r) => !["Assistant name", "Owner name", "Timezone"].includes(r.label)).map((r) => (
            <Field key={r.label} label={r.label} row={r} />
          ))}
        </div>
        <div className="divide-y divide-white/5 pt-2">
          {login && <Toggle label="Start on system startup" on={String(login.value) === "on"} hint={`Shown only. ${login.how}`} />}
          <Toggle label="Enable Telegram integration" on={data.integrations.telegram.connected} hint={data.integrations.telegram.connected ? "Connected." : data.integrations.telegram.why || "Not connected."} />
        </div>
        <p className="pt-3 text-[11px] text-ink-dim">These values live in .env and config.toml, so there is nothing to save here. Change the file and restart.</p>
      </div>
      <SystemStatus data={data} />
    </div>
  );
}

function SystemStatus({ data }: { data: SettingsSummary }) {
  const rows: { name: string; ok: boolean; note: string }[] = [
    { name: "Telegram", ok: data.integrations.telegram.connected, note: data.integrations.telegram.connected ? "connected" : "not connected" },
    ...data.integrations.channels.map((c) => ({ name: `${c.name[0].toUpperCase()}${c.name.slice(1)} channel`, ok: true, note: c.reach })),
    ...data.system.rows.filter((r) => ["Environment", "Version", "Running for"].includes(r.label)).map((r) => ({ name: r.label, ok: true, note: String(r.value) })),
  ];
  const bad = rows.filter((r) => !r.ok).length;
  return (
    <Card icon="M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6z" accent="#20D98A" title="System Status" aside={<StatusChip tone={bad ? "warn" : "ok"}>{bad ? `${bad} to check` : "All good"}</StatusChip>}>
      <ul className="space-y-2.5">
        {rows.map((r) => (
          <li key={r.name} className="flex items-center gap-2.5 text-sm">
            <span aria-hidden className={`h-2.5 w-2.5 rounded-full ${r.ok ? "bg-ok shadow-[0_0_8px_rgba(32,217,138,0.9)]" : "bg-warn"}`} />
            <span className="flex-1">{r.name}</span>
            <span className="text-xs text-ink-dim">{r.note}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function isSection(value: string | null): value is Section {
  return SECTIONS.some(([id]) => id === value);
}

export function Settings() {
  const [params, setParams] = useSearchParams();
  const asked = params.get("section");
  const section: Section = isSection(asked) ? asked : "general";
  const { data, error, loading } = useResource<SettingsSummary>("/api/settings/summary", null, 60_000);
  const title = SECTIONS.find(([id]) => id === section)?.[1] ?? "";

  const body = () => {
    if (section === "memory") return <MemoryFacts />;
    if (section === "audit") return <Audit />;
    if (section === "voice") return <Voice />;
    if (section === "companion") return <Companion />;
    if (section === "people") return <People />;
    if (section === "devices") return <Devices />;
    if (!data) return <Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty>;
    switch (section) {
      case "general": return <General data={data} />;
      case "integrations": return <Integrations data={data.integrations} />;
      case "notifications": return <Rows rows={data.notifications} />;
      case "security": return <Rows rows={data.security} />;
      case "ai":
        return (
          <>
            <Rows rows={data.ai} />
            <p className="mt-4 text-sm">
              Providers, keys, models and who uses which are managed in the{" "}
              <Link className="text-cyan underline" to="/ai">AI Control Center</Link>.
            </p>
          </>
        );
      case "appearance": return <Rows rows={data.appearance} />;
      default: return <System data={data.system} />;
    }
  };

  const open = isSection(asked);
  if (!open) {
    return (
      <>
      <OfficeBackdrop />
      <nav aria-label="Settings sections" className="mx-auto max-w-3xl space-y-3">
        {SECTIONS.map(([id, label, about]) => (
          <button
            key={id}
            onClick={() => setParams(id === "general" ? { section: "general" } : { section: id }, { replace: true })}
            className="glass flex w-full items-center gap-4 px-5 py-4 text-left transition hover:brightness-125"
            style={{ borderColor: `${TONES[id]}88`, background: `linear-gradient(100deg, ${TONES[id]}33, #0b1a2e 60%)`, boxShadow: `0 0 22px ${TONES[id]}40, inset 0 0 26px ${TONES[id]}14` }}
          >
            <span aria-hidden className="grid h-12 w-12 shrink-0 place-items-center rounded-xl border" style={{ color: TONES[id], borderColor: `${TONES[id]}99`, background: `${TONES[id]}1f`, boxShadow: `0 0 14px ${TONES[id]}66` }}>
              <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={ICONS[id]} /></svg>
            </span>
            <span className="min-w-0 flex-1">
              <span className="block font-display text-[17px] font-bold">{label}</span>
              <span className="block text-sm text-ink-dim">{about}</span>
            </span>
            <svg aria-hidden viewBox="0 0 24 24" className="h-5 w-5 text-ink-dim" fill="none" stroke="currentColor" strokeWidth="2"><path d="M9 6l6 6-6 6" /></svg>
          </button>
        ))}
      </nav>
      </>
    );
  }
  return (
    <>
    <OfficeBackdrop />
    <div className="grid items-start gap-4 lg:grid-cols-[13rem_minmax(0,1fr)]">
      <nav aria-label="Settings sections" className="lg:glass flex flex-wrap items-center gap-1 lg:block lg:space-y-0.5 lg:p-2">
        <button className="w-full rounded-lg px-3 py-1.5 text-left text-sm font-semibold text-cyan hover:underline" onClick={() => setParams({}, { replace: true })}>All settings</button>
        {SECTIONS.map(([id, label]) => (
          <button
            key={id}
            type="button"
            aria-current={id === section ? "page" : undefined}
            onClick={() => setParams({ section: id }, { replace: true })}
            className={`hidden w-full items-center gap-2 rounded-lg border px-3 py-1.5 text-left text-sm lg:flex ${id === section ? "border-cyan/50 bg-cyan/10 font-semibold" : "border-transparent text-ink/85 hover:bg-white/5"}`}
          >
            <svg aria-hidden viewBox="0 0 24 24" className="h-4 w-4 shrink-0" style={{ color: TONES[id] }} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={ICONS[id]} /></svg>
            <span className="min-w-0 flex-1">{label}</span>
          </button>
        ))}
        <Link to="/desktop" className="hidden rounded-lg px-3 py-1.5 text-sm text-ink/85 hover:bg-white/5 lg:block">Desktop Control</Link>
      </nav>
      <Card accent={TONES[section]} icon={ICONS[section]} title={section === "general" ? "General Settings" : title}>{body()}</Card>
    </div>
    </>
  );
}

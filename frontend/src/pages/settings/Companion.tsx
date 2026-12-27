import { useState } from "react";
import { Empty } from "../../components/ui";
import { change } from "../../lib/api";
import { useResource } from "../../lib/resource";

export interface CompanionSettings {
  mode: "companion" | "professional" | "quiet";
  flirting: boolean;
  greetings: boolean;
  greet_hours: string;
  pet_names: string[];
  playfulness: "low" | "medium" | "high";
  voice: string;
  voices: string[];
  default_voice: string;
}

const FIELD = "rounded-lg border border-white/10 bg-navy-800/70 px-3 py-2 text-sm";

function Form({ data, save }: { data: CompanionSettings; save: (picks: object) => void }) {
  const [hours, setHours] = useState(data.greet_hours);
  const [names, setNames] = useState(data.pet_names.join(", "));
  const commitNames = () => {
    const wanted = names.split(",").map((n) => n.trim()).filter(Boolean);
    if (wanted.join() !== data.pet_names.join()) save({ pet_names: wanted });
  };
  const pick = (label: string, key: string, value: string, options: [string, string][]) => (
    <label className="flex flex-wrap items-center gap-3 text-sm">
      {label}
      <select aria-label={label} className={FIELD} value={value} onChange={(e) => save({ [key]: e.target.value })}>
        {options.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
      </select>
    </label>
  );
  const tick = (label: string, key: "flirting" | "greetings") => (
    <label className="flex items-center gap-2 text-sm">
      <input type="checkbox" checked={data[key]} onChange={(e) => save({ [key]: e.target.checked })} />
      {label}
    </label>
  );
  return (
    <div className="space-y-4">
      {pick("Mode", "mode", data.mode, [["companion", "Companion"], ["professional", "Professional"], ["quiet", "Quiet"]])}
      <p className="text-[11px] text-ink-dim">Professional is used by itself on calls and in anything written for other people.</p>
      {pick("Playfulness", "playfulness", data.playfulness, [["low", "Low"], ["medium", "Medium"], ["high", "High"]])}
      {tick("Light flirting in Companion mode", "flirting")}
      <label className="flex flex-wrap items-center gap-3 text-sm">
        Pet names (comma separated)
        <input type="text" aria-label="Pet names" className={`${FIELD} w-64`} value={names}
          onChange={(e) => setNames(e.target.value)} onBlur={commitNames}
          onKeyDown={(e) => e.key === "Enter" && commitNames()} />
      </label>
      {tick("Greet me when I come back after a long break", "greetings")}
      <label className="flex flex-wrap items-center gap-3 text-sm">
        Greeting hours
        <input type="text" aria-label="Greeting hours" placeholder="09:00-21:00" className={`${FIELD} w-36`} value={hours}
          onChange={(e) => setHours(e.target.value)} onBlur={() => hours !== data.greet_hours && save({ greet_hours: hours })} />
      </label>
      {pick("Her voice", "voice", data.voice, [["", `Default (${data.default_voice})`], ...data.voices.map((v): [string, string] => [v, v])])}
    </div>
  );
}

/** Settings > Mona: how she talks, when she greets, and a line to hear her. */
export function Companion() {
  const [said, setSaid] = useState("");
  const { data, error, loading, reload } = useResource<CompanionSettings>("/api/companion", null, 30_000);
  if (!data) return <Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty>;
  const send = async (url: string, body: object | undefined, done: string) => {
    const answer = await change("POST", url, body);
    setSaid(answer.ok ? done : answer.message);
    reload();
  };
  return (
    <div className="space-y-4">
      <Form key={JSON.stringify(data)} data={data} save={(picks) => void send("/api/companion", picks, "Saved.")} />
      <button type="button" className="text-sm font-semibold text-cyan hover:underline"
        onClick={() => void send("/api/companion/say", undefined, "Asked her to say something.")}>
        Say something
      </button>
      {said && <p role="status" className="text-sm">{said}</p>}
    </div>
  );
}

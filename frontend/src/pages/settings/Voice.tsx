import { useState } from "react";
import { stamp } from "../../components/kit";
import { Badge, Empty } from "../../components/ui";
import { change, getJson } from "../../lib/api";
import { useResource } from "../../lib/resource";
import { useZone } from "../../lib/zone";
import { TalkSettings } from "./TalkSettings";

export interface VoiceSetup {
  enabled: boolean;
  devices?: string[];
  input_device?: string;
  mic?: { state: string; device: string; problem: string };
  engine?: "local" | "cloud";
  wake?: "ready" | "cloud" | "off";
  problem?: string;
  names?: { name: string; say: string; member: string; sensitivity: number }[];
  learned?: string[];
  last_wake?: { at: string; name: string } | null;
  talk?: { barge_in: boolean | "auto"; follow_up_s: number; wake_sound: boolean; follow_up_sound: boolean; quiet_hours: string };
  echo?: { available: boolean; problem: string };
  resume?: string;
}

const FIELD = "w-full rounded-lg border border-white/10 bg-navy-800/70 px-3 py-2 text-sm";

function Sensitivity({ row, save }: { row: NonNullable<VoiceSetup["names"]>[number]; save: (value: number) => void }) {
  const [value, setValue] = useState(row.sensitivity);
  const commit = () => {
    if (value !== row.sensitivity) save(value);
  };
  return (
    <li className="grid items-center gap-2 py-2 sm:grid-cols-[13rem_1fr_3rem]">
      <span className="text-sm font-medium">"{row.say}"</span>
      <input type="range" min={0} max={1} step={0.05} value={value} aria-label={`Sensitivity for ${row.say}`}
        onChange={(e) => setValue(Number(e.target.value))} onPointerUp={commit} onKeyUp={commit} />
      <span className="text-xs text-ink-dim">{value.toFixed(2)}</span>
    </li>
  );
}

/** Settings > Voice: the microphone, how eagerly each name is heard, and the wake word's state. */
export function Voice() {
  const zone = useZone();
  const [said, setSaid] = useState("");
  const { data, error, loading, reload } = useResource<VoiceSetup>("/api/voice/setup", null, 15_000);

  if (!data) return <Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty>;
  if (!data.enabled) return <Empty>The voice is off. Turn it on with [voice_app] enabled = true.</Empty>;

  const send = async (body: object) => {
    const answer = await change("POST", "/api/voice/setup", body);
    setSaid(answer.ok ? "Saved." : answer.message);
    reload();
  };
  const forget = async (name: string) => {
    if (!window.confirm(`Delete your voice samples of "${name}"? It will be harder to hear until you record them again.`)) return;
    const answer = await change("POST", "/api/voice/setup/forget", { name });
    setSaid(answer.ok ? "Voice samples deleted." : answer.message);
    reload();
  };
  const lookAgain = async () => {
    await getJson("/api/voice/setup?rescan=true").catch(() => setSaid("Could not refresh the list."));
    reload();
  };
  const devices = data.devices ?? [];
  const chosen = data.input_device ?? "";
  const state = data.wake === "ready" ? "Listening on this computer" : data.wake === "cloud" ? "Online transcription" : "Off";
  return (
    <div className="space-y-5">
      <section aria-label="Microphone" className="space-y-2">
        <h3 className="text-sm font-semibold">Microphone</h3>
        <div className="flex flex-wrap items-center gap-3">
          <select aria-label="Input device" className={`${FIELD} sm:max-w-md`} value={chosen}
            onChange={(e) => void send({ input_device: e.target.value })}>
            <option value="">System default</option>
            {chosen && !devices.includes(chosen) && <option value={chosen}>{chosen} (not connected)</option>}
            {devices.map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
          <button type="button" className="text-sm font-semibold text-cyan hover:underline" onClick={() => void lookAgain()}>
            Refresh list
          </button>
        </div>
        {data.mic?.problem && <p className="text-xs text-warn">{data.mic.problem}</p>}
      </section>
      <section aria-label="Wake word" className="space-y-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold">
          Wake word <Badge tone={data.wake === "off" ? "warn" : "ok"}>{state}</Badge>
        </h3>
        {data.problem && <p className="text-xs text-warn">{data.problem}. The double clap and the mic button still work.</p>}
        <p className="text-sm text-ink-dim">
          {data.last_wake ? `Last wake: ${data.last_wake.name}, ${stamp(data.last_wake.at, zone)}.` : "No wake since the voice started."}
        </p>
        {(data.names ?? []).length > 0 && (
          <>
            <p className="text-[11px] text-ink-dim">Higher hears a name more easily, and more often by mistake.</p>
            <ul className="divide-y divide-white/5">
              {(data.names ?? []).map((n) => (
                <Sensitivity key={`${n.name}:${n.sensitivity}`} row={n} save={(sensitivity) => void send({ name: n.name, sensitivity })} />
              ))}
            </ul>
          </>
        )}
        {(data.learned ?? []).map((name) => (
          <p key={name} className="flex flex-wrap items-center gap-3 text-sm">
            <span>"{name}" is matched to recordings of your voice, kept encrypted on this computer.</span>
            <button type="button" className="font-semibold text-bad hover:underline" onClick={() => void forget(name)}>
              Delete voice samples
            </button>
          </p>
        ))}
      </section>
      <TalkSettings data={data} save={(talk) => void send({ talk })} />
      {said && <p role="status" className="text-sm">{said}</p>}
    </div>
  );
}

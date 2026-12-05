import { useEffect, useState } from "react";
import { Action } from "../../components/Action";
import { BUTTON, BUTTON_PRIMARY, FIELD } from "../../components/kit";
import { Switch } from "../../components/Switch";
import { Badge, Card, Empty } from "../../components/ui";
import { change } from "../../lib/api";
import type { Change } from "../../lib/api";
import { useResource } from "../../lib/resource";
import { playAudio, speakAudio } from "../../lib/voice";
import type { EngineUse, Pronunciations, VoiceDoc } from "../../lib/voice";

interface Row {
  word: string;
  en: string;
  hi: string;
}

interface Draft {
  hindi: string;
  english: string;
  elevenEnglish: string;
  elevenHindi: string;
  rate: number;
  spoken: boolean;
  names: Row[];
}

type Language = "hi-IN" | "en-US";
interface Option {
  name: string;
  label: string;
}

const rowsOf = (table: Pronunciations): Row[] =>
  Object.entries(table).map(([word, said]) => ({ word, en: said.en ?? "", hi: said.hi ?? "" }));

const tableOf = (rows: Row[]): Pronunciations =>
  Object.fromEntries(
    rows
      .filter((r) => r.word.trim())
      .map((r) => [r.word.trim(), { ...(r.en.trim() && { en: r.en.trim() }), ...(r.hi.trim() && { hi: r.hi.trim() }) }]),
  );

function Pick({ label, options, value, onPick, onTest, fallbackLabel }: {
  label: string; options: Option[]; value: string; onPick: (name: string) => void;
  onTest: () => Promise<Change>; fallbackLabel?: (name: string) => string;
}) {
  // The saved voice is always selectable, even when the server's list could not be read.
  const known = options.some((o) => o.name === value);
  const saved: Option = { name: value, label: fallbackLabel ? fallbackLabel(value) : value };
  const shown = known ? options : [saved, ...options];
  return (
    <div className="space-y-2">
      <p className="label">{label}</p>
      <div className="flex flex-wrap items-start gap-2">
        <select className={`${FIELD} min-w-[12rem]`} aria-label={`${label} voice`} value={value} onChange={(e) => onPick(e.target.value)}>
          {shown.map((o) => <option key={o.name} value={o.name}>{o.label}</option>)}
        </select>
        <Action label="Test voice" done={() => undefined} run={onTest} />
      </div>
    </div>
  );
}

const used = (n?: EngineUse) => (n ? `${n.today.toLocaleString("en-IN")} today, ${n.total.toLocaleString("en-IN")} in all` : "none yet");

/** AI Control Center > Voice: the engines, which voice speaks each language, how fast, and how names are said. */
export function Voice({ done }: { done: (message: string) => void }) {
  const { data, error, loading, reload } = useResource<VoiceDoc>("/api/voice");
  const [draft, setDraft] = useState<Draft | null>(null);

  useEffect(() => {
    if (!data) return;
    const p = data.profile;
    setDraft({
      hindi: p.hindi, english: p.english, elevenEnglish: p.eleven_english, elevenHindi: p.eleven_hindi,
      rate: p.rate, spoken: p.spoken_replies, names: rowsOf(p.pronounce ?? {}),
    });
  }, [data]);

  if (error && !data) return <Card title="Voice"><Empty>The voice settings are not available. {error}</Empty></Card>;
  if (!data || !draft) return <p className="text-sm text-ink-dim">{loading ? "Loading..." : ""}</p>;

  const magpie = (language: Language) => data.voices.filter((v) => v.language === language);
  const eleven: Option[] = [{ name: "", label: "Default voice" }, ...(data.eleven_voices ?? [])];
  const engine = data.engine;

  const test = (sample: Language, voice: string) => async (): Promise<Change> => {
    try {
      await playAudio(await speakAudio({ sample, voice })).finished;
      return { ok: true, message: "", body: {} };
    } catch (failure) {
      return { ok: false, message: failure instanceof Error ? failure.message : "The sample could not be played.", body: {} };
    }
  };

  const save = async (): Promise<Change> => {
    const result = await change("POST", "/api/voice/profile", {
      hindi: draft.hindi, english: draft.english, rate: draft.rate, spoken_replies: draft.spoken,
      eleven_english: draft.elevenEnglish, eleven_hindi: draft.elevenHindi, pronounce: tableOf(draft.names),
    });
    if (result.ok) reload();
    return { ...result, message: result.ok ? "Voice saved." : result.message };
  };

  const setName = (i: number, part: Partial<Row>) =>
    setDraft({ ...draft, names: draft.names.map((r, j) => (j === i ? { ...r, ...part } : r)) });

  return (
    <div className="space-y-4">
      <Card
        accent="#895CFF"
        title="Engine"
        aside={<Badge tone={engine?.primary_ready ? (engine.primary_paused ? "warn" : "ok") : "warn"}>
          {!engine?.primary_ready ? "ElevenLabs key missing" : engine.primary_paused ? "ElevenLabs paused" : "ElevenLabs ready"}
        </Badge>}
      >
        <div className="space-y-2 text-sm">
          <p className="font-semibold">ElevenLabs (primary) → NVIDIA Magpie (fallback)</p>
          <p className="text-ink-dim">Every spoken reply, alarm voice note and video voiceover tries ElevenLabs first and falls back to Magpie on any failure.
            {engine?.primary_paused && " ElevenLabs refused the key or its quota ran out, so it is skipped for 30 minutes."}
          </p>
          <p>Characters spoken: ElevenLabs {used(engine?.usage?.elevenlabs)}; NVIDIA Magpie {used(engine?.usage?.nvidia)}.</p>
          <p className="text-xs text-ink-dim">This key cannot read the ElevenLabs quota, so only the characters spoken from here are counted. Check the balance on elevenlabs.io.</p>
        </div>
      </Card>
      <Card
        accent="#00BFFF"
        title="Voice profile"
        aside={<Badge tone={data.voices.length ? "ok" : "warn"}>{data.voices.length ? `${data.voices.length} voices` : "list unavailable"}</Badge>}
      >
        <div className="space-y-5">
          {data.error && <p role="alert" className="text-sm text-warn">The voice list could not be read ({data.error}). The saved voices still work.</p>}
          {data.eleven_error && <p role="alert" className="text-sm text-warn">The ElevenLabs voice list could not be read ({data.eleven_error}).</p>}
          <div className="grid gap-5 md:grid-cols-2">
            <Pick label="ElevenLabs English" options={eleven} value={draft.elevenEnglish}
              onPick={(elevenEnglish) => setDraft({ ...draft, elevenEnglish })} onTest={test("en-US", draft.elevenEnglish)} />
            <Pick label="ElevenLabs Hindi" options={eleven} value={draft.elevenHindi}
              onPick={(elevenHindi) => setDraft({ ...draft, elevenHindi })} onTest={test("hi-IN", draft.elevenHindi)} />
          </div>
          <p className="label">Fallback: NVIDIA Magpie</p>
          <div className="grid gap-5 md:grid-cols-2">
            <Pick label="Hindi" options={magpie("hi-IN")} value={draft.hindi} fallbackLabel={(n) => n.split(".").slice(2).join(" ") || n}
              onPick={(hindi) => setDraft({ ...draft, hindi })} onTest={test("hi-IN", draft.hindi)} />
            <Pick label="English" options={magpie("en-US")} value={draft.english} fallbackLabel={(n) => n.split(".").slice(2).join(" ") || n}
              onPick={(english) => setDraft({ ...draft, english })} onTest={test("en-US", draft.english)} />
          </div>
          <label className="flex flex-wrap items-center gap-3 text-sm">
            <span className="label">Speaking speed</span>
            <input type="range" min={0.7} max={1.3} step={0.05} aria-label="Speaking speed" value={draft.rate}
              onChange={(e) => setDraft({ ...draft, rate: Number(e.target.value) })} />
            <span className="w-12 tabular-nums">{draft.rate.toFixed(2)}x</span>
          </label>
          <div className="flex items-center gap-3 text-sm">
            <Switch on={draft.spoken} label="Read replies aloud by default" onFlip={() => setDraft({ ...draft, spoken: !draft.spoken })} />
            <span>
              Read replies aloud by default{" "}
              <span className="text-ink-dim">(the toggle in the command bar menu, once used, wins in that browser)</span>
            </span>
          </div>
        </div>
      </Card>
      <Card accent="#20D98A" title="Pronunciation" sub="Applied before any engine speaks. A Hindi sentence takes the Hindi spelling; the English one is the default.">
        <div className="space-y-2">
          {draft.names.map((r, i) => (
            <div key={i} className="flex flex-wrap items-center gap-2">
              <input className={`${FIELD} w-36`} aria-label="Word" placeholder="word" value={r.word} onChange={(e) => setName(i, { word: e.target.value })} />
              <input className={`${FIELD} w-40`} aria-label="Say in English" placeholder="say in English" value={r.en} onChange={(e) => setName(i, { en: e.target.value })} />
              <input className={`${FIELD} w-40`} aria-label="Say in Hindi" placeholder="say in Hindi (optional)" value={r.hi} onChange={(e) => setName(i, { hi: e.target.value })} />
              <button type="button" className={BUTTON} aria-label={`Remove ${r.word || "word"}`} onClick={() => setDraft({ ...draft, names: draft.names.filter((_, j) => j !== i) })}>Remove</button>
            </div>
          ))}
          <button type="button" className={BUTTON} onClick={() => setDraft({ ...draft, names: [...draft.names, { word: "", en: "", hi: "" }] })}>Add word</button>
        </div>
      </Card>
      <div className="flex flex-wrap items-center gap-2">
        <Action label="Save voice" className={BUTTON_PRIMARY} run={save} done={done} />
      </div>
      <p className="text-xs text-ink-dim">Text written in Devanagari is spoken in the Hindi voice, everything else in the English one.</p>
    </div>
  );
}

import { useEffect, useRef, useState } from "react";
import { FIELD } from "../../components/kit";
import { useResource } from "../../lib/resource";
import { NO_MUSIC, NO_VOICE, musicUrl, trackLabel } from "../../lib/studio";
import type { Wizard } from "../../lib/studio";
import { playAudio, speakAudio } from "../../lib/voice";
import type { VoiceDoc } from "../../lib/voice";

const SAMPLE = "Namaste! Yeh naya collection aapke liye hai.";
const MUSIC_PREVIEW_MS = 20_000;
const SELECT = `${FIELD} block w-full min-w-0 flex-1 disabled:opacity-60`;
const PLAY =
  "grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-cyan/50 text-cyan hover:bg-cyan/10 disabled:opacity-40";

/** The first sentence of the script, so the sample sounds like the video will. */
const sampleOf = (script: string): string => script.trim().split(/(?<=[.!?।])\s/)[0].slice(0, 200) || SAMPLE;

function PlayButton({ label, playing, loading, disabled, onClick }: {
  label: string; playing: boolean; loading: boolean; disabled: boolean; onClick: () => void;
}) {
  return (
    <button type="button" className={PLAY} aria-label={playing ? `Stop ${label}` : `Play ${label}`} aria-pressed={playing} disabled={disabled} onClick={onClick}>
      {loading ? (
        <span className="h-3 w-3 animate-spin rounded-full border-2 border-cyan border-t-transparent" aria-hidden />
      ) : playing ? (
        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="currentColor" aria-hidden><rect x="6" y="6" width="12" height="12" rx="1" /></svg>
      ) : (
        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="currentColor" aria-hidden><path d="M8 5v14l11-7z" /></svg>
      )}
    </button>
  );
}

/** Voice and music for the video, each with a play button. Only one preview plays at a time. */
export function Sound({ w, set }: { w: Wizard; set: (patch: Partial<Wizard>) => void }) {
  const voices = useResource<VoiceDoc>("/api/voice");
  const music = useResource<{ tracks: string[] }>("/api/studio/music");
  const [playing, setPlaying] = useState("");
  const [loading, setLoading] = useState("");
  const [error, setError] = useState("");
  const stopRef = useRef<() => void>(() => undefined);
  const turn = useRef(0);

  const stop = () => {
    turn.current += 1;
    stopRef.current();
    stopRef.current = () => undefined;
    setPlaying("");
    setLoading("");
  };
  useEffect(() => () => stopRef.current(), []);

  const toggle = async (which: "voice" | "music") => {
    const again = playing === which || loading === which;
    stop();
    if (again) return;
    const mine = turn.current;
    setError("");
    if (which === "music") {
      const player = new Audio(musicUrl(w.music));
      const timer = window.setTimeout(() => stop(), MUSIC_PREVIEW_MS);
      player.onended = () => stop();
      stopRef.current = () => { window.clearTimeout(timer); player.pause(); };
      setPlaying("music");
      void player.play().catch(() => { if (mine === turn.current) { stop(); setError("The track could not be played."); } });
      return;
    }
    setLoading("voice");
    try {
      const clip = await speakAudio({ text: sampleOf(w.voiceover), voice: w.voice });
      if (mine !== turn.current) return;
      const playback = playAudio(clip);
      stopRef.current = playback.stop;
      setLoading("");
      setPlaying("voice");
      void playback.finished.then(() => { if (mine === turn.current) stop(); });
    } catch (failure) {
      if (mine !== turn.current) return;
      setLoading("");
      setError(failure instanceof Error ? failure.message : "The sample could not be played.");
    }
  };

  const scripted = Boolean(w.voiceover.trim());
  const eleven = voices.data?.eleven_voices ?? [];
  const magpie = voices.data?.voices ?? [];
  const tracks = music.data?.tracks ?? [];
  const pickVoice = (value: string, label: string) => { stop(); set({ voice: value, voiceLabel: label }); };

  return (
    <>
      <div className="text-xs text-ink-dim">
        <label htmlFor="studio-voice">Voice</label>
        <span className="mt-1 flex items-center gap-2">
          <select
            id="studio-voice"
            className={SELECT}
            disabled={!scripted}
            value={scripted ? w.voice : NO_VOICE}
            onChange={(e) => pickVoice(e.target.value, e.target.selectedOptions[0]?.text ?? "")}
          >
            <option value={NO_VOICE}>No voiceover</option>
            {scripted && <option value="">Default voice</option>}
            {eleven.length > 0 && (
              <optgroup label="ElevenLabs">
                {eleven.map((v) => <option key={v.name} value={v.name}>{v.label || v.name}</option>)}
              </optgroup>
            )}
            {magpie.length > 0 && (
              <optgroup label="NVIDIA Magpie">
                {magpie.map((v) => <option key={v.name} value={v.name}>{v.label || v.name} ({v.language})</option>)}
              </optgroup>
            )}
          </select>
          <PlayButton label="voice sample" playing={playing === "voice"} loading={loading === "voice"} disabled={!scripted || w.voice === NO_VOICE} onClick={() => void toggle("voice")} />
        </span>
        {!scripted && <span className="mt-1 block">Write a script in the Script step to choose a voice.</span>}
        {scripted && voices.error && !voices.data && <span className="mt-1 block text-warn">The voice list could not be read; the saved voice is used.</span>}
      </div>
      <div className="text-xs text-ink-dim">
        <label htmlFor="studio-music">Music</label>
        <span className="mt-1 flex items-center gap-2">
          <select id="studio-music" className={SELECT} value={w.music} onChange={(e) => { stop(); set({ music: e.target.value }); }}>
            <option value="">Random from the library</option>
            <option value={NO_MUSIC}>No music</option>
            {tracks.map((t) => <option key={t} value={t}>{trackLabel(t)}</option>)}
          </select>
          <PlayButton label="music preview" playing={playing === "music"} loading={false} disabled={!w.music || w.music === NO_MUSIC} onClick={() => void toggle("music")} />
        </span>
        {!music.loading && !tracks.length && <span className="mt-1 block">No tracks in the music library yet.</span>}
      </div>
      {error && <p role="alert" className="text-xs text-bad">{error}</p>}
    </>
  );
}

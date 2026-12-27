import { useState } from "react";
import { stamp } from "../../components/kit";
import { Badge, Empty } from "../../components/ui";
import { change } from "../../lib/api";
import { useResource } from "../../lib/resource";
import { useZone } from "../../lib/zone";

interface Person {
  id: string;
  name: string;
  role: string;
  voice: boolean;
  face: boolean;
  outdated: boolean;
  consent: { given_by: string; at: string; version: string; voice: boolean; face: boolean };
  enrolled_at: string;
  last_recognised: string | null;
  note: string;
}

interface Enrolling {
  name: string;
  role: string;
  voice: boolean;
  face: boolean;
  phrases: number;
  phrases_needed: number;
  seconds: number;
  seconds_needed: number;
  faces: number;
  faces_needed: number;
  say: string;
  ready: boolean;
}

export interface Identity {
  statement: string;
  locked: boolean;
  problem: string;
  people: Person[];
  deleted: number;
  roles: string[];
  guard_private: boolean;
  guard_ready: boolean;
  microphone: string;
  recording: boolean;
  camera_on: boolean;
  voice: { model_installed: boolean };
  face: { state: string; note: string };
  consent: { version: string; voice: string; face: string };
  enrolment: Enrolling | null;
}

type Send = (method: "POST" | "DELETE", path: string, body?: object) => Promise<Record<string, unknown> | null>;

const FIELD = "w-full rounded-lg border border-white/10 bg-navy-800/70 px-3 py-2 text-sm";
const LINK = "text-sm font-semibold text-cyan hover:underline disabled:opacity-50";
const BUTTON = "rounded-full border border-cyan/50 bg-cyan/10 px-4 py-1.5 text-sm font-semibold text-cyan hover:bg-cyan/20 disabled:opacity-50";
const DANGER = "text-sm font-semibold text-bad hover:underline disabled:opacity-50";

/** Shown the whole time a device is open, by this page's own action or as the service reports it. */
function Live({ on, children }: { on: boolean; children: string }) {
  if (!on) return null;
  return (
    <p role="alert" className="flex items-center gap-2 rounded-lg border border-bad/60 bg-bad/15 px-3 py-2 text-sm font-semibold text-bad">
      <span aria-hidden className="h-3 w-3 animate-pulse rounded-full bg-bad" /> {children}
    </p>
  );
}

/** A second press on the page itself: the app window has no browser dialogs. */
function Sure({ label, ask, act, busy }: { label: string; ask: string; act: () => void; busy: boolean }) {
  const [asked, setAsked] = useState(false);
  if (!asked) return <button type="button" className={DANGER} disabled={busy} onClick={() => setAsked(true)}>{label}</button>;
  return (
    <span className="inline-flex flex-wrap items-center gap-3 text-sm">
      {ask}
      <button type="button" className={DANGER} disabled={busy} onClick={() => { setAsked(false); act(); }}>Yes, {label.toLowerCase()}</button>
      <button type="button" className={LINK} onClick={() => setAsked(false)}>Keep</button>
    </span>
  );
}

function Start({ data, send, busy }: { data: Identity; send: Send; busy: boolean }) {
  const [name, setName] = useState("");
  const [role, setRole] = useState("");
  const [voice, setVoice] = useState(false);
  const [face, setFace] = useState(false);
  const faceReady = data.face.state === "ready";
  const begin = () => void send("POST", "/enrol", {
    name, role, consent: { given_by: name, version: data.consent.version, voice, face },
  });
  return (
    <section aria-label="Enrol a person" className="space-y-3">
      <h3 className="text-sm font-semibold">Enrol a person</h3>
      <p className="text-sm text-ink-dim">The person must be here, read the text below and tick the box themselves.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <input aria-label="Name" placeholder="Name" maxLength={60} className={FIELD} value={name} onChange={(e) => setName(e.target.value)} />
        <select aria-label="Role" className={FIELD} value={role} onChange={(e) => setRole(e.target.value)}>
          <option value="">Choose a role</option>
          {data.roles.map((r) => <option key={r} value={r}>{r}</option>)}
        </select>
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-1" checked={voice} onChange={(e) => setVoice(e.target.checked)} />
        <span><b>Voice.</b> {data.consent.voice}</span>
      </label>
      <label className={`flex items-start gap-2 text-sm ${faceReady ? "" : "opacity-60"}`}>
        <input type="checkbox" className="mt-1" checked={face} disabled={!faceReady} onChange={(e) => setFace(e.target.checked)} />
        <span><b>Face{faceReady ? "" : " (not available)"}.</b> {faceReady ? data.consent.face : ""} {data.face.note}</span>
      </label>
      <button type="button" className={BUTTON} disabled={busy || !name.trim() || !role || !(voice || face)} onClick={begin}>I agree, start</button>
      {!data.voice.model_installed && <p className="text-[11px] text-ink-dim">The first enrolment downloads the recognition model once (30 MB).</p>}
    </section>
  );
}

function Steps({ data, at, send, busy, record }: { data: Identity; at: Enrolling; send: Send; busy: boolean; record: (path: string) => void }) {
  return (
    <section aria-label="Enrolling" className="space-y-3">
      <h3 className="text-sm font-semibold">Enrolling {at.name} ({at.role})</h3>
      {at.voice && (
        <>
          <p className="text-sm text-ink-dim">Press Record, then read this aloud. Only {at.name} should speak.</p>
          <blockquote className="rounded-lg border border-white/10 bg-navy-800/70 px-4 py-3 text-base">{at.say}</blockquote>
          <p className="text-sm">{at.phrases} of {at.phrases_needed} phrases, {Math.round(at.seconds)} of {at.seconds_needed} seconds of speech</p>
          {data.microphone && <p className="text-xs text-warn">{data.microphone}</p>}
        </>
      )}
      {at.face && <p className="text-sm">{at.faces} of {at.faces_needed} pictures</p>}
      <div className="flex flex-wrap items-center gap-4">
        {at.voice && <button type="button" className={BUTTON} disabled={busy || Boolean(data.microphone)} onClick={() => record("/enrol/phrase")}>Record</button>}
        {at.face && <button type="button" className={BUTTON} disabled={busy} onClick={() => void send("POST", "/enrol/face")}>Take a picture</button>}
        <button type="button" className={BUTTON} disabled={busy || !at.ready} onClick={() => void send("POST", "/enrol/finish")}>Finish</button>
        <button type="button" className={LINK} onClick={() => void send("POST", "/enrol/cancel")}>Cancel</button>
      </div>
    </section>
  );
}

function Row({ person, send, busy, zone }: { person: Person; send: Send; busy: boolean; zone: string }) {
  const [name, setName] = useState<string | null>(null);
  const [note, setNote] = useState(person.note);
  const path = `/people/${encodeURIComponent(person.id)}`;
  const rename = async () => {
    if (await send("POST", `${path}/rename`, { name })) setName(null);
  };
  return (
    <li className="space-y-2 py-4">
      <div className="flex flex-wrap items-center gap-3">
        {name === null ? <b className="text-base">{person.name}</b> : (
          <input aria-label={`New name for ${person.name}`} className={`${FIELD} sm:max-w-xs`} maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
        )}
        <Badge>{person.role}</Badge>
        <Badge tone={person.voice && !person.outdated ? "ok" : "warn"}>{person.outdated ? "voice: enrol again" : person.voice ? "voice" : "no voice"}</Badge>
        <Badge tone={person.face ? "ok" : undefined}>{person.face ? "face" : "no face"}</Badge>
        {name === null
          ? <button type="button" className={LINK} onClick={() => setName(person.name)}>Rename</button>
          : <button type="button" className={LINK} disabled={busy} onClick={() => void rename()}>Save name</button>}
      </div>
      <p className="text-xs text-ink-dim">
        Enrolled {stamp(person.enrolled_at, zone)}. Consent by {person.consent.given_by}, {stamp(person.consent.at, zone)}, wording {person.consent.version}.{" "}
        {person.last_recognised ? `Last recognised ${stamp(person.last_recognised, zone)}.` : "Not recognised since the service started."}
      </p>
      <input aria-label={`Note about ${person.name}`} placeholder="Note (information only: it gives no permission)" maxLength={200} className={FIELD}
        value={note} onChange={(e) => setNote(e.target.value)} onBlur={() => { if (note !== person.note) void send("POST", `${path}/note`, { note }); }} />
      <div className="flex flex-wrap items-center gap-4">
        {person.voice && person.face && (
          <>
            <Sure label="Withdraw voice" ask="The voice template is deleted." busy={busy} act={() => void send("POST", `${path}/withdraw`, { kind: "voice" })} />
            <Sure label="Withdraw face" ask="The face template is deleted." busy={busy} act={() => void send("POST", `${path}/withdraw`, { kind: "face" })} />
          </>
        )}
        <Sure label="Delete" ask={`Delete ${person.name} and withdraw the consent? This cannot be undone.`} busy={busy} act={() => void send("DELETE", path)} />
      </div>
    </li>
  );
}

function answerText(body: Record<string, unknown>): string {
  if (body.status === "recognised") return `Sounds like ${String(body.name)} (${String(body.role)}), ${String(body.confidence)} confidence.`;
  if (body.status === "not_enough_speech") return "Not enough speech. Say a full sentence.";
  if (body.status === "not_available") return "The recognition model is not on this computer yet. Enrol someone first.";
  return body.status === "uncertain" ? "Not certain who this is." : "Unknown speaker.";
}

/** Settings > People and voices. The microphone is the service's own; this page never opens one. */
export function People() {
  const zone = useZone();
  const [said, setSaid] = useState("");
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const { data, error, loading, reload } = useResource<Identity>("/api/identity", null, 3_000);

  if (!data) return <Empty>{loading ? "Loading..." : `${error || "Could not load."} Try again shortly.`}</Empty>;

  const send: Send = async (method, path, body) => {
    setBusy(true);
    setSaid("");
    const answer = await change(method, `/api/identity${path}`, body ?? {});
    setBusy(false);
    setSaid(answer.message);
    reload();
    return answer.ok ? answer.body : null;
  };
  const record = async (path: string) => {
    setRecording(true);
    const body = await send("POST", path);
    setRecording(false);
    if (body && path === "/test") setSaid(answerText(body));
  };
  const everyone = (
    <Sure label="Delete everyone" ask="All profiles and templates are deleted. This cannot be undone." busy={busy}
      act={() => void send("DELETE", "", { confirm: "delete all" })} />
  );
  return (
    <div className="space-y-6">
      <p className="text-sm font-semibold">{data.statement}</p>
      <Live on={recording || data.recording}>Recording: the microphone is listening to this phrase</Live>
      <Live on={data.camera_on}>The camera is on</Live>
      {said && <p role="status" className="text-sm">{said}</p>}
      {data.locked ? (
        <section aria-label="Locked" className="space-y-3">
          <p className="text-sm text-warn">{data.problem}</p>
          {everyone}
        </section>
      ) : (
        <>
          <section aria-label="People" className="space-y-2">
            {data.people.length === 0 && <p className="text-sm text-ink-dim">Nobody has enrolled. Every speaker is unknown.</p>}
            <ul className="divide-y divide-white/5">
              {data.people.map((p) => <Row key={p.id} person={p} send={send} busy={busy} zone={zone} />)}
            </ul>
            {data.people.length > 0 && !data.enrolment && (
              <div className="flex flex-wrap items-center gap-4">
                <button type="button" className={BUTTON} disabled={busy || Boolean(data.microphone)} onClick={() => void record("/test")}>Test: who am I?</button>
                {everyone}
              </div>
            )}
            {data.people.length > 0 && data.microphone && <p className="text-xs text-warn">{data.microphone}</p>}
            {data.guard_private && !data.guard_ready && (
              <p className="text-xs text-warn">guard_private is on but no owner is enrolled, so by voice nobody can use private information or tools.</p>
            )}
          </section>
          {data.enrolment
            ? <Steps data={data} at={data.enrolment} send={send} busy={busy} record={(path) => void record(path)} />
            : <Start data={data} send={send} busy={busy} />}
        </>
      )}
    </div>
  );
}

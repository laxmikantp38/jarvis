import { useState } from "react";
import type { ReactNode } from "react";
import { Brand } from "../../components/Brand";
import { BUTTON, BUTTON_PRIMARY, FIELD } from "../../components/kit";
import { Card, Empty } from "../../components/ui";
import { change } from "../../lib/api";
import { useResource } from "../../lib/resource";
import { Sound } from "./Sound";
import { ZoomImage } from "./ZoomImage";
import {
  FORMAT, MAX_SCENES, MAX_TOTAL_SECONDS, STEPS, STYLE_LABEL, blankScene, catalogueUrl, emptyWizard, engineUrl, firstProblem, moveScene,
  musicText, payloadOf, productUrl, stepProblem, totalSeconds, voiceText,
} from "../../lib/studio";
import type { CatalogueDoc, EngineDoc, ProductDoc, Style, StudioDoc, Wizard as WizardState } from "../../lib/studio";

const PAGE = 24;

function ProductStep({ w, set, studio }: {
  w: WizardState; set: (patch: Partial<WizardState>) => void; studio: StudioDoc;
}) {
  const space = studio.workspaces.find((s) => s.key === w.project);
  const [typed, setTyped] = useState("");
  const [words, setWords] = useState("");
  const [offset, setOffset] = useState(0);
  const list = useResource<CatalogueDoc>(space ? catalogueUrl(space.brand, words, offset) : null);
  const picked = useResource<ProductDoc>(space && w.productUrl ? productUrl(space.brand, w.productUrl) : null);
  return (
    <div className="space-y-4">
      {!studio.workspaces.length && <Empty>No business workspace has a brand yet, so there is nothing to make a video for.</Empty>}
      {studio.workspaces.length > 0 && !space && <Empty>Choose a project in Video Settings to browse its catalogue.</Empty>}
      {space && (
        <>
          <form
            className="flex flex-wrap gap-2"
            onSubmit={(e) => { e.preventDefault(); setWords(typed.trim()); setOffset(0); }}
            role="search"
          >
            <input className={`${FIELD} min-w-[14rem] flex-1`} placeholder="Search the catalogue (kurta, saree...)" aria-label="Search the catalogue" value={typed} onChange={(e) => setTyped(e.target.value)} />
            <button className={BUTTON} type="submit">Search</button>
          </form>
          {!list.data ? (
            <Empty>{list.loading ? "Reading the catalogue..." : `${list.error || "Could not load."} Try again shortly.`}</Empty>
          ) : list.data.products.length ? (
            <>
              <ul className="scroll grid max-h-[32rem] grid-cols-2 gap-2 overflow-y-auto sm:grid-cols-3" aria-label="Products">
                {list.data.products.map((p) => (
                  <li key={p.url}>
                    <button
                      type="button"
                      aria-pressed={w.productUrl === p.url}
                      onClick={() => set({ productUrl: p.url, productTitle: p.title, title: w.title || p.title })}
                      className={`flex w-full flex-col gap-1.5 rounded-lg border p-1.5 text-left text-xs ${w.productUrl === p.url ? "border-cyan/60 bg-cyan/15 text-cyan" : "border-white/10 hover:bg-white/5"}`}
                    >
                      {p.image ? (
                        <ZoomImage src={p.image} alt={p.title} className="aspect-[3/4] w-full" />
                      ) : (
                        <span aria-hidden="true" className="block aspect-[3/4] w-full rounded-lg bg-white/5" />
                      )}
                      {p.title}
                    </button>
                  </li>
                ))}
              </ul>
              <p className="flex items-center justify-between text-xs text-ink-dim">
                <span>{offset + 1}-{offset + list.data.products.length} of {list.data.total}</span>
                <span className="flex gap-2">
                  <button className={BUTTON} disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous page</button>
                  <button className={BUTTON} disabled={offset + PAGE >= list.data.total} onClick={() => setOffset(offset + PAGE)}>Next page</button>
                </span>
              </p>
            </>
          ) : (
            <Empty>No product matches that search.</Empty>
          )}
        </>
      )}
      {w.productUrl && (
        <div className="rounded-xl border border-white/10 p-3 text-sm">
          {picked.data ? (
            <div className="flex flex-wrap gap-3">
              {picked.data.images.slice(0, 3).map((src) => (
                <ZoomImage key={src} src={src} alt={picked.data?.title ?? ""} className="h-32 w-24" />
              ))}
              <div className="min-w-0 flex-1">
                <p className="font-semibold">{picked.data.title}</p>
                <p className="text-ink-dim">{[picked.data.category, picked.data.price].filter(Boolean).join(" · ")}</p>
                <p className="mt-1 line-clamp-3 text-xs text-ink-dim">{picked.data.description}</p>
              </div>
            </div>
          ) : (
            <p className="text-ink-dim">{picked.loading ? "Reading the product..." : `Selected: ${w.productTitle}`}</p>
          )}
        </div>
      )}
    </div>
  );
}

function ScenesStep({ w, set }: { w: WizardState; set: (patch: Partial<WizardState>) => void }) {
  const edit = (id: number, patch: Partial<WizardState["scenes"][number]>) =>
    set({ scenes: w.scenes.map((s) => (s.id === id ? { ...s, ...patch } : s)) });
  const nextId = Math.max(0, ...w.scenes.map((s) => s.id)) + 1;
  return (
    <div className="space-y-4">
      <label className="block text-xs text-ink-dim">
        Title
        <input className={`${FIELD} mt-1 w-full`} value={w.title} onChange={(e) => set({ title: e.target.value })} />
      </label>
      <label className="block text-xs text-ink-dim">
        Concept
        <textarea className={`${FIELD} mt-1 w-full`} rows={2} value={w.concept} onChange={(e) => set({ concept: e.target.value })} placeholder="The idea in a line: why this product, what feeling" />
      </label>
      <ol className="space-y-3">
        {w.scenes.map((s, i) => (
          <li key={s.id} className="rounded-xl border border-white/10 p-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-display font-extrabold text-cyan">Scene {i + 1}</span>
              <input className={`${FIELD} min-w-[12rem] flex-1`} placeholder="On-screen caption" aria-label={`Scene ${i + 1} caption`} value={s.caption} onChange={(e) => edit(s.id, { caption: e.target.value })} />
              <label className="flex items-center gap-1 text-xs text-ink-dim">
                <input className={`${FIELD} w-16`} type="number" min={1} max={15} aria-label={`Scene ${i + 1} seconds`} value={s.seconds} onChange={(e) => edit(s.id, { seconds: e.target.value })} />
                sec
              </label>
              <button className={BUTTON} aria-label={`Move scene ${i + 1} up`} disabled={i === 0} onClick={() => set({ scenes: moveScene(w.scenes, i, -1) })}>Up</button>
              <button className={BUTTON} aria-label={`Move scene ${i + 1} down`} disabled={i === w.scenes.length - 1} onClick={() => set({ scenes: moveScene(w.scenes, i, 1) })}>Down</button>
              <button className={BUTTON} aria-label={`Remove scene ${i + 1}`} disabled={w.scenes.length === 1} onClick={() => set({ scenes: w.scenes.filter((x) => x.id !== s.id) })}>Remove</button>
            </div>
            <input className={`${FIELD} mt-2 w-full`} placeholder="What the camera does (optional)" aria-label={`Scene ${i + 1} motion`} value={s.prompt} onChange={(e) => edit(s.id, { prompt: e.target.value })} />
          </li>
        ))}
      </ol>
      <p className="flex flex-wrap items-center justify-between gap-2 text-sm text-ink-dim">
        <span>{w.scenes.length} of {MAX_SCENES} scenes · {totalSeconds(w.scenes)} of {MAX_TOTAL_SECONDS} seconds</span>
        <button className={BUTTON} disabled={w.scenes.length >= MAX_SCENES} onClick={() => set({ scenes: [...w.scenes, blankScene(nextId)] })}>Add scene</button>
      </p>
    </div>
  );
}

function VoiceStep({ w, set }: { w: WizardState; set: (patch: Partial<WizardState>) => void }) {
  return (
    <div className="space-y-4">
      <label className="block text-xs text-ink-dim">
        Voiceover text
        <textarea className={`${FIELD} mt-1 w-full`} rows={5} value={w.voiceover} onChange={(e) => set({ voiceover: e.target.value })} placeholder="Spoken script. Leave empty for a silent video." />
      </label>
      <label className="block text-xs text-ink-dim">
        End card text
        <input className={`${FIELD} mt-1 w-full`} value={w.endCard} onChange={(e) => set({ endCard: e.target.value })} placeholder="Optional line on the closing card" />
      </label>
    </div>
  );
}

function ReviewStep({ w, studio }: { w: WizardState; studio: StudioDoc }) {
  const space = studio.workspaces.find((s) => s.key === w.project);
  return (
    <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[9rem_1fr]">
      <dt className="text-ink-dim">Workspace</dt><dd>{space?.name ?? w.project}</dd>
      <dt className="text-ink-dim">Product</dt><dd>{w.productTitle || w.productUrl}</dd>
      <dt className="text-ink-dim">Format</dt><dd>{FORMAT}</dd>
      <dt className="text-ink-dim">Style</dt><dd>{w.style ? STYLE_LABEL[w.style] : "Suggested by the product"}</dd>
      <dt className="text-ink-dim">Title</dt><dd>{w.title || w.productTitle}</dd>
      <dt className="text-ink-dim">Scenes</dt>
      <dd>
        <ol className="list-decimal pl-4">{w.scenes.map((s) => <li key={s.id}>{s.caption} ({s.seconds}s)</li>)}</ol>
      </dd>
      <dt className="text-ink-dim">Voiceover</dt><dd>{w.voiceover || "none (silent)"}</dd>
      <dt className="text-ink-dim">Voice</dt><dd>{voiceText(w)}</dd>
      <dt className="text-ink-dim">Music</dt><dd>{musicText(w.music)}</dd>
    </dl>
  );
}

const SELECT = `${FIELD} mt-1 block w-full disabled:opacity-100`;

function Settings({ w, set, studio, onGenerate, busy, status, onProject }: {
  w: WizardState; set: (patch: Partial<WizardState>) => void; studio: StudioDoc; onGenerate: () => void; busy: boolean;
  status: ReactNode; onProject: () => void;
}) {
  const space = studio.workspaces.find((s) => s.key === w.project);
  const seconds = totalSeconds(w.scenes);
  const engine = useResource<EngineDoc & { style?: string }>(space && w.productUrl ? engineUrl(space.brand, w.productUrl, w.style) : null);
  const suggested = !w.style && engine.data?.style ? STYLE_LABEL[engine.data.style] : "";
  return (
    <aside aria-label="Video Settings" className="space-y-3">
      <section className="glass space-y-3 p-4">
        <h2 className="font-display text-[17px] font-bold">Video Settings</h2>
        <label className="block text-xs text-ink-dim">
          Project
          <span className="flex items-center gap-2">
            {space && <Brand space={space.key} name={space.name} size={30} />}
            <select
              className={`${SELECT} flex-1`}
              value={w.project}
              onChange={(e) => { set({ project: e.target.value, productUrl: "", productTitle: "" }); onProject(); }}
            >
              <option value="">Choose a project</option>
              {studio.workspaces.map((s) => <option key={s.key} value={s.key}>{s.name}</option>)}
            </select>
          </span>
        </label>
        <label className="block text-xs text-ink-dim">
          Format
          <select className={SELECT} disabled value="f"><option value="f">{FORMAT}</option></select>
        </label>
        <label className="block text-xs text-ink-dim">
          Style
          <select className={SELECT} value={w.style} onChange={(e) => set({ style: e.target.value as Style })}>
            <option value="">{suggested ? `From the product: ${suggested}` : "From the product"}</option>
            <option value="lookbook">{STYLE_LABEL.lookbook}</option>
            <option value="flatlay">{STYLE_LABEL.flatlay}</option>
          </select>
        </label>
        <p className="text-xs text-ink-dim">
          Engine: <span className="text-ink">{engine.data?.label || "Free edit · ₹0"}</span>
        </p>
        <label className="block text-xs text-ink-dim">
          Duration
          <select className={SELECT} disabled value="d"><option value="d">{seconds} sec ({w.scenes.length} {w.scenes.length === 1 ? "scene" : "scenes"})</option></select>
        </label>
        <Sound w={w} set={set} />
        <button type="button" className="btn-glow w-full rounded-xl px-4 py-2.5 text-sm font-bold disabled:opacity-50" disabled={busy} onClick={onGenerate}>
          {busy ? "Sending..." : "Generate Video"}
        </button>
      </section>
      {status}
    </aside>
  );
}

/** The create-video wizard: step list on the left, preview and the open step in the middle, settings on the right. */
export function Wizard({ studio, initialProject, sent, preview, status }: {
  studio: StudioDoc; initialProject: string; sent: (message: string) => void; preview?: ReactNode; status?: ReactNode;
}) {
  const start = studio.workspaces.some((s) => s.key === initialProject) ? initialProject : "";
  const [w, setW] = useState<WizardState>(() => emptyWizard(start));
  const [step, setStep] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (patch: Partial<WizardState>) => setW((current) => ({ ...current, ...patch }));

  const go = (to: number) => {
    // Going forward checks the step left; reaching the review checks every step before it.
    const wrong = to <= step ? "" : to === STEPS.length - 1 ? firstProblem(w) : stepProblem(step, w);
    setError(wrong);
    if (!wrong) setStep(to);
  };

  const send = async () => {
    const wrong = firstProblem(w);
    if (wrong) return setError(wrong);
    if (busy) return;
    setBusy(true);
    setError("");
    const result = await change("POST", "/api/studio/videos", payloadOf(w));
    setBusy(false);
    if (!result.ok) return setError(result.message);
    setW(emptyWizard(start));
    setStep(0);
    sent(result.message);
  };

  return (
    <div className="grid flex-1 gap-4 lg:grid-cols-[15rem_minmax(0,1fr)] xl:grid-cols-[clamp(13rem,13vw,20rem)_minmax(0,1fr)_clamp(18rem,19vw,28rem)]">
      <nav aria-label="Wizard steps" className="glass self-start p-3">
        <ol className="space-y-1.5">
          {STEPS.map((name, i) => (
            <li key={name}>
              <button
                className={`flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-[15px] font-medium ${i === step ? "bg-cyan/15 text-ink shadow-[inset_0_0_0_1px_rgba(0,191,255,0.5)]" : "text-ink-dim hover:text-ink"}`}
                aria-current={i === step ? "step" : undefined}
                onClick={() => go(i)}
              >
                <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-full border text-sm font-bold ${i === step ? "border-cyan bg-cyan text-navy-950 shadow-[0_0_12px_rgba(0,191,255,0.7)]" : i < step ? "border-ok text-ok" : "border-cyan/50 text-cyan"}`}>{i < step ? "✓" : i + 1}</span>
                {name}
              </button>
            </li>
          ))}
        </ol>
        <p className="mt-3 px-3 text-xs text-ink-dim">Format: {FORMAT}</p>
      </nav>
      <div className="grid min-w-0 items-start gap-4 2xl:grid-cols-[minmax(0,1fr)_auto]">
        <Card title={STEPS[step]}>
          {step === 0 && <ProductStep w={w} set={set} studio={studio} />}
          {step === 1 && <ScenesStep w={w} set={set} />}
          {step === 2 && <VoiceStep w={w} set={set} />}
          {step === 3 && <ReviewStep w={w} studio={studio} />}
          {error && <p role="alert" className="mt-3 text-sm text-bad">{error}</p>}
          <div className="mt-4 flex justify-between gap-2">
            <button className={BUTTON} disabled={step === 0} onClick={() => go(step - 1)}>Back</button>
            {step < STEPS.length - 1 ? (
              <button className={BUTTON_PRIMARY} onClick={() => go(step + 1)}>Next</button>
            ) : (
              <button className={BUTTON_PRIMARY} disabled={busy} onClick={send}>{busy ? "Sending..." : "Send to the manager"}</button>
            )}
          </div>
        </Card>
        {preview}
      </div>
      <div className="self-start lg:col-span-2 xl:col-span-1">
        <Settings w={w} set={set} studio={studio} onGenerate={send} busy={busy} status={status} onProject={() => setError("")} />
      </div>
    </div>
  );
}

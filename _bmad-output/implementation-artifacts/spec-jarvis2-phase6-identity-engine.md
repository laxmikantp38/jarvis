---
title: 'JARVIS 2.0 phase 6: shared Identity Engine (voice now, face ready for a camera)'
type: 'feature'
created: '2026-12-27'
status: 'approved'
baseline_commit: 'c8c2b23 plus the uncommitted phase 1-4a work'
---

## Intent
One engine that all seven members ask "who is speaking?". It knows only people who enrolled themselves, says unknown for everybody
else, and **never authorises anything**. Voice works on this computer now; face code is built and tested on test images only, and
stays off (no camera here).

## Rules that must hold (each has a test)
1. Enrolment is explicit: the person's name, role and a recorded consent (who, when, wording version, voice and face separately).
   No enrolment from background talk, old recordings, photos, Telegram or social media. No automatic template updates.
2. Below the threshold or too close to a second profile = `unknown` or `uncertain`. Never a guess. Too little speech (under about
   2 s) = `not enough speech`.
3. Voice and face disagree = `uncertain`, with both pieces of evidence kept in the result, never merged into one name.
4. The speaker and a person being talked about are separate fields ("Call Sarthak" said by the owner: speaker owner, mentioned Sarthak).
5. No approval, permission or power path reads an identity result. A test asserts that `app/execution` and the approval code do not
   import the module, and the result type says `authorises = False`.
6. No raw audio or image is written to disk or logs. Templates never leave the computer and never enter memory, prompts,
   the knowledge packs, backups in plain form or Telegram.
7. Delete removes the templates at once, from the store and its older copies, and leaves only a note that a profile was
   deleted (no name). Consent withdrawn = the same.

## Design
- `src/aos/domain/identity/` (profiles, consent, evidence, decision rules: pure), `src/aos/app/identity/` (engine, enrolment),
  `src/aos/adapters/identity/` (encrypted store, voice embedder, face embedder).
- **Store:** its own file `data/<env>/identity/identity.enc`, not the main database. AES-256-GCM (`cryptography`, installed), fresh nonce
  each write, version and environment as associated data, atomic replace. The key is random, in the OS keyring service `aos`, created at
  first enrolment. No key or a failed check = locked state with a clear message, never a silent new store over the old one. The key is
  never logged, printed or backed up beside the file. Exclude the file from the cloud-synced backup copy.
- **Voice:** sherpa-onnx `SpeakerEmbeddingExtractor` (installed). Candidate: 3D-Speaker CAM++ or ERes2Net English VoxCeleb from the
  k2-fsa release `speaker-recongition-models` (their spelling). Read the licence on the upstream model card first and record it; use
  only one that allows commercial use. Pin the sha256; download on first enrolment through the same code as `kws_model.py`.
  Enrolment: at least 5 phrases and 20 s of speech, quality checks (level, clipping, one speaker), mean of normalised embeddings plus
  spread. Decision on cosine score and margin to the next profile.
- **Diarisation:** "who spoke when" on a given buffer, by embedding of voiced segments and clustering. Only for a talk already open.
- **Face:** OpenCV YuNet + SFace (Apache/MIT; InsightFace models are non-commercial, do not use). Off by default, capability-checked, a camera
  indicator flag, frames in memory only. No camera = "not available". No liveness claim: state plainly that a photo could fool it.
- **Use in a talk:** when a talk opens and enough speech has arrived, one check in a thread, at most every 30 s; the result (name,
  role, confidence word) goes to the member as a short note, `unknown speaker` otherwise. A non-owner or unknown speaker gets polite
  help but no private memory, business data, approvals or desktop actions **only if** `identity.guard_private = true` (default off until the
  owner is enrolled and has tested it). This only removes access, never adds any. Provide the hook and API; the voice
  package itself is being changed by another builder, so integrate there with the smallest edit, last, after re-reading.
- **API** (loopback guards as the rest): list, status, start / phrase / finish / cancel enrolment, test, rename, permissions note, delete one, delete all.
  Mutations need the same local-interface protection as L3 decisions. Never return templates.
- **Interface:** Settings > People and voices: name, role, voice profile, face profile, consent, enrolled date, last recognised, Enrol, Test, Delete,
  with the consent text and a visible recording indicator. It is used inside the native app window: no browser-only features, and the mic
  is the service's, not the page's.
- Text in the interface: "Recognition is a convenience. It never approves anything."

## Limits
Never commit, push, git stash / checkout / reset, start the service, open a real microphone or camera, enrol anyone, touch `config.toml`,
existing secrets or the live data. Tests use an in-memory keyring and temporary folders. No assistant name in source. Do not edit
`platforms/mac` or `linux`. Files under 500 lines. Loaded only when used; report memory and time per check.

## Tests
Unit tests for every rule above with fake embedders; tampered file, wrong key, missing key, crash during write, concurrent write; API guards.
With the real voice model on generated speech (Windows voices): same voice against other voices, with the true numbers, and a note that
synthetic voices do not prove accuracy on real people. Face: real models on licence-free or generated images only if available; otherwise fakes.

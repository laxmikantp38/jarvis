---
title: 'JARVIS 2.0 phase 2: local wake word, microphone recovery and picker'
type: 'feature'
created: '2026-12-27'
status: 'approved'
baseline_commit: '7dfa85f'
---

## Intent
The owner must call several times. The gate is loudness plus Groq Whisper: 251 of 397 sounds were dropped as too
short, 55 of 146 transcripts were invented from noise, and all speech near the mic goes to the cloud. Replace the
gate with a detector on the computer. **No audio leaves the computer before a wake.** Evidence and design:
`_bmad-output/planning-artifacts/jarvis-2-audit-architecture-cost.md` sections 3, 4 and 7.

## Behaviour
- **Detector:** sherpa-onnx `KeywordSpotter` (Apache; wheels exist for all systems), model
  `sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01` from the k2-fsa GitHub release `kws-models`
  (tar.bz2 sha256 `f170013b4716e41b62b9bfd809687c207cef798ef9bc6534d524e17af9b6561a`). Use int8 encoder and joiner
  with the non-int8 decoder, tokens and bpe.model, one thread. A working trial is in
  `C:\Users\laxmi\AppData\Local\Temp\claude\s\740333335962\scratchpad\kws` (`t.py`, `tts.ps1`, `m/`, `wav/`);
  threshold 0.15 and score 1.5 were best there.
- **Model file:** downloaded once by `run.py` setup into `data/models/` (gitignored), sha256 checked, safe extraction of
  only the needed files, clear message when offline. Never downloaded silently while listening.
- **Keywords:** built from the configured assistant name, `wake_names` and the team's first names; per-name sensitivity;
  custom names allowed. Names under 4 letters ("Dev") need "hey <name>". Each opens that member directly.
- **`[voice_app] wake_engine = "local"`** (default) | "cloud" (the old gate, kept until this one is accepted).
  A missing or broken model must NOT fall back to the cloud: clap and the mic button still work and the state says why.
- **Do not lose the sentence:** there is no transcript any more, so keep a ring buffer from just before the name, keep
  recording while the live session connects, then send it, so "Jarvis, open YouTube" in one breath works. Bound
  the buffer. Name only → short greeting as today. Respect the echo gate.
- **Instant acknowledgement:** a short local sound and the existing wake state within 300 ms of detection
  (`wake_sound = true`).
- **No double wake:** a refractory period; the voice's own output never wakes it (existing playing/tail facts).
- **Do not disturb:** the name alone is detected locally; only then may that one utterance be transcribed for the resume
  phrase. Keep "name twice" and the other current rules.
- **Microphone:** `input_device` setting (name, empty = system default); detect a dead or vanished stream (no chunks for
  a few seconds, or a PortAudio error), reopen with a capped backoff, fall back to the default device, return to the chosen
  one when it is back. State shows it. Muted keeps the stream closed. List devices through the API.
- **Interface:** in Settings, a small Voice section: device picker, sensitivity, wake engine state, last wake time. Same
  style and guards as the rest. Persist picks the way other runtime choices are kept, not by editing config.toml.
- **Measure:** counters in the log without any spoken text: detections per name, wake to connected time, reconnects. The
  `debug_audio` option logs detection scores only in local mode.
- **Tuning tool:** `run.py voice-test` (service stopped or muted): guides the owner through saying each name 20 times and
  2 minutes of ordinary talk, reports hits, misses, false wakes and detection delay per name, suggests a sensitivity,
  keeps audio in memory only unless he agrees, and prints a short table. Also `--files <folder>` for WAV files.
- **Light:** loaded only when the voice is on; target under 5% of one core and under 100 MB extra. Measure it.

## Limits
Never commit, push, start the service, open the real microphone, or change config.toml or secrets. No assistant name
in source (test_naming_rule); the keyword comes from settings. Shared code works on Windows, macOS and Linux; do not
edit `src/aos/platforms/mac` or `linux`. Another builder is changing `host.py`, the Telegram channel, `app/system/`,
the header and titles at the same time: do not edit those; re-read shared files (`settings.py`, `config.example.toml`,
`run.py`) just before a small edit. Add dependencies to `pyproject.toml` and `requirements.txt` (pinned) and install
only those into `.venv`. Files stay under 500 lines.

## Tests
Unit tests with a fake detector: wake per member, short names, buffer keeps the command, no transcriber call before a
wake, missing model never uses the cloud, refractory, own voice ignored, do not disturb, mic loss and return, muted. One
test with the real model on generated WAVs, skipped when the model is absent. Report real numbers for the trial WAVs
through the new code, clean and with noise at 10 dB.

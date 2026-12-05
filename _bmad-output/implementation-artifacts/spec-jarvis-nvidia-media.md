---
title: 'NVIDIA-only AI media: Magpie TTS, Parakeet/Whisper ASR, Nemotron VL vision, FFmpeg video pipeline, capability report'
type: 'feature'
created: '2026-11-29'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\AUDIT-AND-PLAN.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner has no fal or OpenAI keys and will not buy them (owner correction, 2026-11-29). Every AI media feature must use NVIDIA via the existing NVIDIA key. Today, voiceover, voice-note transcription and video generation depend on `adapters/media/fal_media.py`, `openai_media.py` and `transcribe.py`.

**Verified on the owner's key, 2026-11-29:**
- **Works:**
  - Magpie TTS Multilingual over gRPC: `grpc.nvcf.nvidia.com:443`, function-id `877104f7-e885-42b9-8de8-f6e4c6303969`. Supports hi-IN (11 voices) and en-US (34 voices); output is 22,050 Hz, 16-bit mono PCM.
  - Parakeet 1.1B RNNT multilingual ASR: function-id `71203149-d3b7-4460-8231-1be2543a1fca`. Hindi and English were exact.
  - Whisper large-v3 ASR: function-id `b702f636-f60c-4a3d-a6f4-f3568c13bd7d`.
  - Nemotron 3.5 Super VL image understanding: `integrate.api.nvidia.com/v1/chat/completions`, model `nvidia/nemotron-3.5-super-vl-120b-a12b`.
- **Not available:**
  - Cosmos3 Nano video generation: `ai.api.nvidia.com/v1/cosmos/nvidia/cosmos3-nano` returns 404 on this key.
  - Cosmos Reason 2: returns 404.
  - Magpie Zero-Shot voice cloning: needs an access request.
  - Audio2Face-3D: outputs blendshapes only, and needs a 3D renderer.
  - Local GPU: the machine has none (Intel HD 530 only), so no local NIM or Cosmos.
- **Tools:** ffmpeg 9.0.2 is bundled in the venv via `imageio-ffmpeg`.

The assistant's display name is configuration only. Never write it in source, docs, UI text or assets.

**Approach:** Add NVIDIA speech and vision adapters behind the existing media ports and remove the fal and OpenAI requirement. Build an FFmpeg template video pipeline that makes real MP4s, clearly labelled as template-made. Keep a Cosmos adapter wired behind a live availability probe, so it switches on by itself when the key gains access. Show a capability report.

## Boundaries & Constraints

**Always:**

**Speech adapter** (`adapters/media/nvidia_speech.py`, using `nvidia-riva-client`, added pinned to `pyproject.toml`):
- **TTS:** Magpie Multilingual, default voices Hindi `Magpie-Multilingual.HI-IN.Aria` and English `Magpie-Multilingual.EN-US.<pick one natural voice>`. Text in Devanagari or containing Hindi goes to hi-IN; otherwise en-US. Long text is chunked by sentence.
- **ASR:** Parakeet multilingual first, with language hi-IN or en-US. Use Whisper large-v3 as a fallback when Parakeet returns empty or errors, and for unknown or Hinglish input.
- **Errors:** timeouts and errors come back as plain errors, never as crashes.
- **Key:** taken from the existing `secret("nvidia_api_key")`, and only ever server-side.

**Voice profiles:**
- Config `[voice]` sets the default voices per language, the speaking rate if supported, and whether spoken replies are on.
- AI Control Center gets a "Voice" panel: profile selects listing the real voices from the server config (cached), plus a "Test voice" button that plays a short sample.

**Voice features:**
- **Spoken replies:**
  - New guarded endpoint `POST /api/voice/speak {text}`, which returns `audio/wav`.
  - The command bar plays the assistant's reply aloud when the owner turns voice replies on (a toggle in the "…" menu, remembered).
- **Voice commands in the browser:**
  - New guarded `POST /api/voice/transcribe` (multipart audio from MediaRecorder, webm/ogg/wav), which converts with ffmpeg to 16 kHz mono WAV and runs ASR.
  - The command bar mic records and sends the text through `/api/command`.
  - The browser Web Speech API stays only as an optional fallback.
- **Telegram voice notes in:** replace the OpenAI transcription in `transcribe.py` with the NVIDIA ASR.
- **Telegram voice-message alarms and scheduled voice reminders:**
  - The alarm and trigger channel gains "telegram-voice". The message is synthesised, converted to OGG/Opus with ffmpeg, and sent with `send_voice` alongside the text.
  - If TTS fails, the text alone is sent and the failure noted.
- **Audio storage:** under `data/<env>/media/voice/`, with pruning after `keep_days`.

**Vision:**
- Nemotron VL is used for product-image understanding in the content studio: describe the product, suggest scenes and captions.
- Video understanding samples a few frames with ffmpeg and sends them as images.
- This replaces any OpenAI vision use.

**Video:**
- **FFmpeg template pipeline** (`adapters/media/ffmpeg_video.py`) produces real MP4 files, 9:16 1080×1920 by default:
  - inputs are the product images from the catalogue or approved assets, with Ken-Burns motion and transitions;
  - captions are burned in from the script;
  - the voiceover comes from Magpie TTS;
  - music is optional, from an owner folder `[studio] music_folder`; with none, there is no music;
  - the brand end card uses the real logo assets.
- Every asset made this way is labelled `generator: template` and shown as "Template video (not AI footage)" in My Videos.
- The existing `marketing.make_video` flow and the Content Studio wizard use it whenever no AI video generator is available.
- **Cosmos adapter:**
  - `adapters/media/nvidia_cosmos.py` implements the documented request: `model_mode`, `prompt`, `resolution`, `num_frames`, `fps`, `seed`, returning `b64_video`.
  - It is enabled only when a cached probe (at most once a day, or on demand from the AI Control Center) succeeds.
  - Its output is labelled `generator: nvidia-cosmos` (AI footage).
  - It is never claimed to work while the probe fails.

**Remove the fal and OpenAI requirement:**
- Remove `fal_media.py` and `openai_media.py` and their wiring, settings, registry entries, keys UI and tests.
- Remove the casting use of OpenAI or fal. Casting photos then come only from owner-uploaded files.
- Keep a backup of the removed files in `backups/code/` first.
- Never add another paid provider.

**Capability report:**
- `GET /api/ai/capabilities` lists, for each capability (TTS, ASR, voice cloning, image understanding, video understanding, AI video generation, template video, avatar animation):
  - status: works / unavailable / needs request / needs local GPU;
  - the provider and model;
  - when it was last checked, and why.
- Probes are cheap and cached. They are never run in tests.
- AI Control Center shows it as a table, and a "Check again" button re-runs the probes (guarded).

**Tests:**
- Pytest with fakes (no network) for: language routing, chunking, the ASR fallback, the voice endpoints and their guards, the Telegram voice alarm (fake channel), the ffmpeg pipeline (makes a tiny real MP4 from two generated images and a silent WAV, checked with ffprobe or imageio), labelling, the capability report, and Cosmos disabled on a 404 probe.
- Vitest for the voice panel, the capability table and the "Template video" label.

- Decision (owner, 2026-11-29): continuous run pre-approved; NVIDIA-first.

**Never:**
- No fal or OpenAI and no paid third parties.
- No key in frontend code or logs.
- Never claim AI video generation when it is template editing.
- No hard-coded product name.
- No git commits.
- No real Telegram sends or real NVIDIA calls in tests.

</frozen-after-approval>

## Verification

- `bash scripts/gate.sh` green; `cd frontend && npx tsc --noEmit && npx vitest run` green.
- Live (done by the main session): `/api/ai/capabilities`; speak an English and a Hindi sentence; transcribe them back; render one template MP4 from real catalogue images; and one Telegram voice alarm to the owner's own chat.

## Implementation Notes

- **Verified live 2026-11-29:**
  - The capability report is correct. TTS, ASR, image understanding, video understanding and template video work. Voice cloning needs a request. AI video is unavailable (404). Avatar needs a local GPU.
  - TTS: English 0.8 s, Hindi 0.5 s.
  - ASR: about 0.5 s with a language; Auto takes about 1 s after one 6 s Whisper timeout (Whisper hosted is down on NVIDIA's side, so the breaker plus a parallel Parakeet pick).
  - A template MP4 was made from the real Anarkali product photos: 14.5 s, 1080×1920, h264 plus AAC, captions, logo, labelled template. It is a draft awaiting approval.
  - A telegram-voice alarm fired at 12:55: text plus `sendVoice` 200.
  - Registry retirement removed fal and the OpenAI media rows; NVIDIA and Anthropic are intact; backup in `backups/pre-nvidia-media/`.
- **Second test key:** the owner pasted a second key. Cosmos3-Nano is 404 on both keys, on both the documented endpoint and chat completions. The key was not stored.

## Review Triage Log

- **Patched (all 10):** voice alarm async; Auto/Hinglish default; per-sentence TTS routing; upload cap 411; Telegram voice-note download errors; atomic audio files and clip cleanup; probes outside the lock with failure TTL and a disk cache; gRPC close and cancel; narrow retirement; frontend audio stop and mic guard.
- **Plus:** conversation window minimise/maximise.
- **Plus:** Whisper breaker and parallel Parakeet pick.
- **Deferred:** Hinglish is transcribed in Devanagari (no Hinglish model); critical alarms via `Waking` escalation are text-only.

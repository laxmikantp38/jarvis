---
title: 'Jarvis Voice: a light desktop app (Windows, Ubuntu, macOS) for real-time spoken conversation with the CEO and the team'
type: 'feature'
created: '2026-12-05'
status: 'superseded'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\prds\prd-jarvis-intelligence-platform-2026-12-05.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner wants to talk to the assistant and the team the way Mark-LVIII talks: instant, natural, interruptible speech, always listening for the wake word. He wants it as an OS application on Windows, Ubuntu and macOS, not in the browser: "browser taking too much load and reduce the performance" (2026-12-05). The browser hands-free mode depends on an open Chrome/Edge tab, and the speech-to-text → model → text-to-speech chain is slow.

The owner ran Mark-LVIII on this PC. It uses the Gemini Live API (`models/gemini-3.1-flash-live-preview`, `api_version v1beta`) with native audio in and out, mic and speaker streaming through `sounddevice`, echo handling, session resumption and tool calls while speaking. Its licence is CC BY-NC 4.0, and the owner's businesses are commercial, so **no code may be copied from it**. Build our own implementation of the same public technique.

**Verified 2026-12-05:** with the owner's stored Gemini key (keyring `aos/gemini_api_key`), a Live session connected in 0.8 s and returned the first audio in 1.5 s, using `genai.Client(api_key=…, http_options={"api_version": "v1beta"})` and model `models/gemini-3.1-flash-live-preview`. Without `v1beta` and the `models/` prefix, the server answers 404.

**Approach:** A separate, optional Python process, `python run.py voice` (and a packaged launcher per OS). It is a small native desktop window plus the voice engine. It talks to the running Jarvis service only through its local HTTP API (`http://127.0.0.1:8420`), so all permissions, approvals, the activity log and the ON/OFF switch still apply.
1. **Wake gate (always on, cheap).**
   - The mic is read in 30 ms frames. A simple energy voice-activity detector (numpy RMS with a noise floor) cuts speech segments.
   - Each segment of 0.4–6 s is sent to Groq Whisper (`whisper-large-v3-turbo`, keyring `aos/groq_api_key`) for a transcript.
   - If the transcript starts with the wake word (the configured `agent_name`, with tolerance for mishearings like the browser `wakeWord.ts`), the conversation opens.
   - "<name> team <member>" picks that member. "<name>" alone, or followed by anything else, picks the CEO.
   - No local AI model (PRD §25 item 15). No audio leaves the PC except speech segments for wake detection and an open conversation.
2. **Conversation (Gemini Live).**
   - A Live session opens for the chosen person: system instruction = that member's persona (from the Jarvis API, the same persona text the team uses), a prebuilt Gemini voice per member, audio in and out, and input and output transcription.
   - The words after the wake word are sent as the first turn. After that the mic streams straight into the session, so follow-ups need no wake word.
   - The session closes after 30 s with no speech (configurable), and the app goes back to the wake gate.
   - The owner can interrupt the voice at any time; Live's own voice-activity detection handles barge-in.
   - Echo: while the voice is playing, mic audio is not sent until a short tail after playback ends (a measured output-latency tail, like the screenshot's "echo tail").
3. **Tools while speaking** (function calls on the Live session, each one a call to the Jarvis API):
   - `ask_team(member, request)` posts to `/api/command` as the owner's message to that member. It waits for the job's reply (polling `/api/conversation` for that job, up to 120 s, saying "working on it" if it takes longer than 8 s) and returns the reply text for the voice to speak.
   - `team_status()` returns who is doing what.
   - `approvals_waiting()` lists them; approving is not allowed by voice (read only).
   - `system_power()` reads the ON/OFF state.
   - Small talk and quick questions are answered by Live itself, in persona; real work goes through `ask_team`.
4. **Reliability:** on a dropped connection (`1006`) or a session time limit, reconnect with the session-resumption handle and carry on. If the Live connection fails 3 times, fall back for that turn to Groq Whisper → `/api/command` → the reply spoken via `/api/voice/speak` (ElevenLabs, the member's voice).
5. **Desktop window:** a small, always-on-top-optional window in `tkinter` (in the standard library, so it is light and works on all three OSes, with no browser and no Qt).
   - It shows a status orb (listening / heard wake word / talking to <member> / speaking / off) and the live transcript of the last few turns.
   - It has a mic on/off button (off means the mic stream is closed entirely), a "who" selector, and the power state.
   - It minimises to the taskbar or dock.
6. **Cross-platform run and autostart:**
   - Launchers: `scripts/jarvis-voice.bat` (Windows), `scripts/jarvis-voice.sh` (Linux), `scripts/Jarvis Voice.command` (macOS).
   - Optional autostart helpers (`run.py voice --install-autostart` / `--remove-autostart`): a Windows Startup shortcut, a Linux `~/.config/autostart/jarvis-voice.desktop`, and a macOS `~/Library/LaunchAgents/…plist`.
   - Packaging into single executables is documented with a PyInstaller spec, but not built here: building needs each OS.

**Owner addition (2026-12-05, later the same day):**
- It starts on system startup by default once installed.
- The app's own off/power button EXITS the app completely: the process ends, the mic is closed, and no background or tray copy is left.
- It can be reopened from a desktop icon.
- So `run.py voice --install` does three things: (1) installs autostart (Windows Startup folder shortcut, Linux `~/.config/autostart/jarvis-voice.desktop`, macOS LaunchAgent plist); (2) creates a desktop icon (Windows `Desktop\Jarvis Voice.lnk` via a small PowerShell/WScript shortcut call, Linux `~/Desktop/jarvis-voice.desktop` marked trusted/executable plus the applications menu entry, macOS `~/Desktop/Jarvis Voice.command` or a minimal `.app` bundle wrapper); (3) uses the existing `jarvis.ico`/app icon from `frontend/public/assets/studio/app-512.png`, converted as needed.
- `--uninstall` removes all of them.
- Closing the window with X also exits.
- Only one copy runs at a time (a lock file): a second launch brings the first window forward or exits.

Owner decisions (2026-12-05): an OS app, not the browser; always listening for the wake word; "<name> team <member>"; Mark-LVIII-style conversation; light on resources; Gemini, Groq and ElevenLabs keys provided.

## Boundaries & Constraints

**Always:**
- **Light:**
  - Idle is the wake gate only: an RMS check per frame, and a cloud transcript only for speech segments. Target under 2% CPU and under 120 MB RAM idle.
  - No Qt, no browser engine, no local model.
  - The Live session exists only during a conversation.
- **Isolation:** the app is its own process. If it crashes, the Jarvis service is unaffected. It reads keys from the same keyring (cross-platform keyring backends: Windows Credential Manager, macOS Keychain, Linux Secret Service). It never writes keys to files or logs.
- **Respect Jarvis:**
  - When `/api/system/power` is OFF, the wake word is still heard, but the reply is the refusal line, spoken.
  - Every team request goes through `/api/command`, so it is logged (`command.received`, channel `voice-app`) and permission-checked.
- **Voices:** prebuilt Gemini voices per member, configurable under `[voice_app]` in `config.toml`. Defaults: CEO Charon, Dev Puck, Ananya Kore, Meera Aoede, Zoya Leda. If a name is refused, fall back to the default voice with a log line.
- **Privacy:**
  - The mic button off means the stream is closed.
  - A clear status orb shows when the mic is live.
  - No audio is saved to disk, except an optional debug flag that is off by default.
- **Settings `[voice_app]`:** `live_model`, `idle_close_s = 30`, `vad_threshold`, `voices.<member>`, `wake_extra_aliases`, `api_base = "http://127.0.0.1:8420"`.

**Never:**
- No code copied from Mark-LVIII. No approvals or publishing by voice. No local AI models. No change to the Jarvis service's behaviour beyond small read endpoints the app needs (for example persona text per member, if not already exposed).
- No git commits. Never write the assistant's name in source; the wake word comes from config.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| CEO | "<name>, what's on today?" | Live session as CEO; spoken answer within about 2 s of finishing speaking | — |
| Team | "<name> team Zoya, make a reel for the ruby jhumki" | Zoya's voice says she's on it; `ask_team` posts the job; her real reply is spoken when it is ready | Over 120 s: "it's still running, I'll message you when it's done" |
| Follow-up | 10 s later "and add a Hinglish caption" | Same session, no wake word needed | — |
| Idle | 30 s silence | Session closed; back to the wake gate | — |
| No wake word | room conversation | Nothing opens; segments are only transcribed for the wake check | — |
| Interrupt | owner talks over the voice | Voice stops; listens | — |
| Echo | the voice is speaking | Not heard as the owner | — |
| Dropped | `1006` | Reconnects with the resumption handle; the conversation continues | 3 failures: fallback path for that turn |
| Power OFF | the switch is off | The refusal line is spoken | — |
| Jarvis down | API unreachable | Orb shows "Jarvis service not running"; Live can still chat, but `ask_team` says the team is unreachable | — |
| Mic off | button off | Stream closed; orb grey | — |
| OS | Windows / Ubuntu / macOS | Runs from the launcher; autostart install and remove work | Missing PortAudio on Linux: a clear message (`sudo apt install libportaudio2`) |

</frozen-after-approval>

## Code Map

- New package `src/aos/voice_app/`. Keep each module under the 500-line cap and keep logic pure where possible:
  - `wake.py`: the energy VAD segmenter and wake parsing, reusing the browser `wakeWord.ts` rules ported to Python. Pure, so it can be tested with synthetic frames.
  - `transcribe.py`: Groq Whisper client (with the `User-Agent` header; Groq's firewall needs it).
  - `live.py`: the Gemini Live session: connect (`v1beta`, `models/` prefix), send and receive audio, transcription, tool calls, resumption and reconnect.
  - `tools.py`: the Jarvis API client (`ask_team`, `team_status`, `approvals_waiting`, `system_power`), stdlib `urllib`.
  - `audio.py`: `sounddevice` input and output streams, 16 kHz input and 24 kHz output (Live's formats), echo gating, output-latency measurement.
  - `window.py`: the tkinter window.
  - `engine.py`: the state machine tying them together.
  - `autostart.py`: the per-OS autostart install and remove.
- `src/aos/entrypoints/cli/`: a `voice` subcommand in `run.py`'s CLI. Find how `eval` is wired and follow it.
- If personas are not exposed: a read-only `GET /api/team/personas` (member → name, title, persona text, voice).
- `config.example.toml`: the `[voice_app]` block. `scripts/` launchers. `docs/voice-app.md`: setup per OS (Linux PortAudio note; macOS mic permission prompt).
- `pyproject` or requirements: add `google-genai` and `sounddevice` (already installed in the venv by the owner).
- Tests: wake parsing and VAD segmentation (pure), the engine state machine with fake audio, fake Live and fake API, the tools client against a fake HTTP server, and autostart file generation per OS (paths only, in a temp home). No real network or mic in tests.

## Tasks & Acceptance

**Execution:**
- [ ] wake, transcribe, live, tools, audio, engine, window, autostart modules.
- [ ] the CLI `voice` subcommand, launchers, config block, docs.
- [ ] the persona endpoint if needed.
- [ ] tests (pure and fakes), plus the full pytest, ruff and mypy.
- [ ] Live: I (the orchestrator) run it on this Windows PC with the real mic and speaker. Do not run the app against the live mic yourself.

**Acceptance Criteria:**
- Given the app running and the owner saying "<name> team Zoya, what are you working on?", then Zoya's voice answers in about 2 s, and her actual status comes from the Jarvis API.
- Given 10 idle minutes, then the app's CPU stays under 2% and no Live session is open.
- Given `run.py voice --install-autostart` on each OS, then the right autostart file is written (verified by the tests per OS).

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`: expected all pass
- `.venv\Scripts\python.exe -m ruff check src tests` and `-m mypy src`: expected clean

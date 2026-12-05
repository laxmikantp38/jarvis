---
title: 'Jarvis: voice lives inside Jarvis (always listening, mic icon mutes, screen colour shows state) and Jarvis opens as a desktop app'
type: 'feature'
created: '2026-12-06'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\prds\prd-jarvis-intelligence-platform-2026-12-05.md'
  - 'D:\projects\jarvis\_bmad-output\implementation-artifacts\spec-jarvis-desktop-voice.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner tried the separate Jarvis Voice app. The voice itself works: the wake word, Gemini Live, team tools and mute were verified live on 2026-12-06 ("Yes, Laxmikant." in about 2 s). But he does not want a separate app. His words:
- "currently have a icon on virtual office for mic; on that I need the functionality by default always in listening mode";
- "when click on that it will mute and change some color in the screen";
- "no need a separate";
- "convert as windows app; will run as application, not on browser".

**Approach:**
1. **Voice moves into the Jarvis service.** The service already runs at Windows login through the startup script and owns the PC session. The tested engine in `src/aos/voice_app/` (wake gate, Groq transcribe, Gemini Live, audio with echo tail, tools, reconnect, persona style, activity log) is reused as an in-process module.
   - It starts with the service when `[voice_app] enabled = true` (the default, since the owner wants it always listening).
   - It uses the PC mic and speaker directly through `sounddevice`, so there is no browser speech recognition and no browser audio.
   - Team tools call the service's own internals or its local API. Keep the existing "@member request" form, so voice can never approve or publish.
2. **The mic icon controls it.** The existing header mic button (`frontend/src/components/HandsFree.tsx`, shown on the Virtual Office and every page) becomes the control for the service voice.
   - Default state: listening. A click mutes; another click unmutes.
   - The browser `SpeechRecognition` path in `useHandsFree` is removed (or used only as a fallback when the service voice is unavailable, e.g. no mic device).
   - API: `GET /api/voice/live` → `{state, muted, member, mic_ok}`; `POST /api/voice/live {muted: bool}`.
   - The state is pushed on the event bus as `voice.state` (listening / wake / thinking / speaking / muted / error / off), so the UI updates live.
3. **Screen colour shows the state** (UI only, light CSS):
   - **muted:** a pink-red (#ff3366) edge glow around the whole viewport, and the office centrepiece (`CoreFx`) and mic icon turn pink-red;
   - **listening:** a faint cyan (#00d4ff) edge;
   - **wake heard:** a brief amber (#ffb547) flash;
   - **thinking / working:** orange (#ff6b00);
   - **speaking:** green (#20d98a), pulsing gently with the voice level carried in `voice.state` (throttled to about 10 updates/s);
   - **error / no mic:** red #ff3355;
   - **Jarvis OFF:** grey.

   The colours ease over about 250 ms. A small status text sits by the mic icon ("Listening for '<name>'", "Talking to Zoya", "Muted").
4. **Jarvis opens as a desktop application.** `python run.py app` opens the existing dashboard in a native window with `pywebview` (Edge WebView2 on Windows, WKWebView on macOS, GTK/Qt on Linux). It is not a browser tab, with no tabs, extensions or browser UI. Window title from config, icon from `frontend/public/assets/studio/app-512.png`.
   - `run.py app --install` creates a desktop icon and a start-menu or applications entry, plus autostart of the app window at login (reuse `voice_app/autostart.py`, re-pointed). `--uninstall` removes them.
   - Closing the window closes the app window only. The Jarvis service keeps running in the background, as today (Telegram, scheduled work and the voice need it). The header power switch still turns Jarvis OFF.
   - Single window: a second launch focuses the first.
5. **Remove the separate voice app:** the PyQt6 window (`qt_parts.py`, `window.py`), `run.py voice`, its launchers and its desktop and autostart entries. Keep the engine modules. Drop the PyQt6 optional extra if nothing else needs it.

Owner decisions (2026-12-06): voice inside the current Jarvis; always listening by default; mic icon = mute toggle; screen colour feedback; a desktop app instead of a browser; Gemini, Groq and ElevenLabs keys present.

## Boundaries & Constraints

**Always:**
- **Light (PRD §20, J-24):**
  - the voice module is imported only when enabled;
  - idle is the wake gate only (an RMS check per 1024-sample chunk, a Groq transcript only for speech segments);
  - the Live session exists only during a conversation;
  - muted closes the mic stream entirely.
  - Target: the service adds under 2% CPU idle with voice on.
- **Isolation:**
  - The voice runs in its own thread or asyncio loop inside the service. A crash in it is caught, logged and shown as state "error" on the icon, and never takes the service down.
  - If no mic device is present, the state is `error` with "no microphone found" and the service carries on.
- **Respect Jarvis:**
  - the ON/OFF switch: when OFF, the refusal line is spoken and no Live session opens;
  - team work goes through the normal command path (logged as channel `voice-app`, permission-checked, never approving or publishing).
- **Privacy:** no audio is saved. The mic state is always visible on the icon. Muted means the mic stream is closed.
- **Desktop window:** the native window loads `http://127.0.0.1:8420`. If the service is not up yet, it shows a small "Starting Jarvis…" page and retries every 2 s.
- **Settings `[voice_app]`:** `enabled = true`, `start_muted = false`, plus the existing voice settings. `[app]`: `window_width`, `window_height`.

**Never:**
- No browser speech recognition when the service voice works. No separate voice window. No local AI model.
- No git commits. Never write the assistant's name in source (it comes from config).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Startup | PC boots | Service starts; voice listening; icon cyan | No mic: icon red "no microphone found" |
| Talk | "<name> team Zoya, what are you on?" | Zoya answers through the PC speaker; screen speaking-green pulse | — |
| Mute | click the mic icon | Mic stream closed; pink-red edge glow and pink centrepiece; status "Muted" | — |
| Unmute | click again | Back to listening; cyan | — |
| Jarvis OFF | header power off | Spoken refusal on wake; grey | — |
| Voice crash | exception in the engine | State error, logged; the service keeps running | Retry on the next unmute |
| App window | open the desktop icon | Native window with the dashboard; no browser | Service down: "Starting Jarvis…" with retry |
| Close window | click X | Window closes; service and voice keep running | — |
| Second launch | open the icon again | Focuses the existing window | — |
| OS | Windows / Ubuntu / macOS | App window and voice work; install and uninstall create and remove the icons | Linux PortAudio missing: clear message |

</frozen-after-approval>

## Code Map

- **Reuse:** `src/aos/voice_app/` engine modules. Refactor `engine.py` so it runs headless inside the service, publishing state through a callback instead of the Qt window. Delete `qt_parts.py`, `window.py` and the voice CLI path in `run.py` and `src/aos/voice_app/__main__.py` (keep `run.py` ≤ 500 lines).
- **Service:**
  - new `src/aos/entrypoints/service/voice_wiring.py` starts and stops the engine with the host (`entrypoints/service/host.py`);
  - `voice.state` added to the event TYPES (`domain/events/entry.py`);
  - new `src/aos/entrypoints/api/voice_live_api.py` with the GET and POST routes.
- **Frontend:**
  - `components/HandsFree.tsx` and `lib/useHandsFree.ts`: switch to the service voice API and event stream;
  - new `components/ScreenGlow.tsx` (viewport edge glow by state), mounted in `app/Shell.tsx`;
  - `components/fx/CoreFx.tsx`: take the voice state colour (pink-red when muted);
  - keep the design otherwise unchanged.
- **Desktop app:** new `src/aos/desktop/app.py` (pywebview window, single instance, the starting page), a `run.py app` subcommand, and `--install`/`--uninstall` reusing `voice_app/autostart.py` (moved to `src/aos/desktop/autostart.py`). Rename the shortcuts to the app (from the configured name).
- **Docs:** `docs/desktop-app.md` (all three OSes).
- **Tests:**
  - the service voice start, stop and crash isolation with fakes;
  - the API routes;
  - state events;
  - frontend: mic toggle calls the API, ScreenGlow colour per state, CoreFx muted colour;
  - desktop app: install file generation per OS (temp home) and the single-instance lock;
  - remove the tests for the deleted Qt window and voice CLI.

## Tasks & Acceptance

**Execution:**
- [x] headless engine inside the service, plus wiring, API and events.
- [x] mic icon on the service voice; ScreenGlow; CoreFx colour.
- [x] desktop app window, install and uninstall.
- [x] remove the separate voice app pieces.
- [x] tests; full pytest, ruff, mypy; tsc and vitest.
- [ ] Live: I (the orchestrator) restart the service, test talk, mute and screen colours, then run `run.py app --install`. Do not restart services, use the real mic or install icons yourself.

**Acceptance Criteria:**
- Given the PC has just started, when the owner says "<name> team Zoya, what are you working on?", then Zoya answers through the speaker without any window or browser open.
- Given the owner clicks the mic icon, then the mic closes and the screen shows the pink-red muted state, until clicked again.
- Given the desktop icon is clicked, then Jarvis opens in its own window, not a browser.

## Implementation Notes

- `voice.state` is a transient event type: `EventBus.broadcast` hands it to live streams with id 0 and never writes it to the log (level updates run about 10/s while speaking). The SSE frame has no `id:` line, and the frontend's `openStream` delivers id-0 events without moving its resume point. The LiveProvider routes them to a small store (`lib/useHandsFree.ts`), so they never re-render the page or reload the overview.
- The browser `SpeechRecognition` hands-free loop is removed (not kept as a fallback); the header mic is the service voice only.
- `run.py --install-autostart` no longer writes the Edge `--app` opener; `run.py app --install` installs the native window's autostart and removes the old opener and the old "<name> Voice" entries. `--install` refuses when pywebview is missing, so a broken icon is never installed.
- Owner addition (2026-12-06, mid-build): direct wake names, `[voice_app] wake_names = {name = "member key"}`, with the same mishearing tolerance; a key not on the team yet is ignored with a log line. `voices` accepts any member key.

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`, `-m ruff check src tests`, `-m mypy src`: expected clean
- `cd frontend && npx tsc --noEmit && npx vitest run`: expected clean
- 2026-12-06 review: full pytest exit 0, ruff clean, mypy clean (371 files), frontend built. Live from the 01:05 restart: /api/voice/live shows the voice running inside the service (wake word Dev, Gemini Live connected, team_status tool). `run.py app --install` added the Startup, Desktop (OneDrive) and Start-menu Jarvis.lnk and removed the old Edge opener and the voice shortcuts; the service's PersonalAgentOS.vbs is untouched. The app window was opened for the owner.

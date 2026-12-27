# The desktop app and the voice

Two things, both on the PC the service runs on:

- **The voice lives inside the service.** It starts with the service (at Windows login, through
  the startup script) and is always listening for the wake word through the PC's own mic and
  speaker. No browser, no window needed. The header mic icon mutes it.
- **The app window.** `python run.py app` opens the dashboard in its own native window instead
  of a browser tab. Closing the window closes only the window: the service, the voice,
  Telegram and the scheduled work keep running. To stop everything, use
  **System > Shut down <name> completely** in the top bar (also in the owner menu, top right); opening the app again starts it all. See
  [deployment.md](deployment.md#quit-and-start-again).

## The voice

- **Wake gate (always on, light).** The mic is read in 64 ms chunks and a plain loudness check
  cuts speech segments. Only segments of 0.4 to 6 s go to Groq Whisper for a transcript. A
  transcript that starts with a wake name opens a conversation:
  - "<name>, what's on today?" goes to the Chief of Staff (`<name>` is the configured assistant name);
  - "<name> team Zoya, make a reel for the ruby jhumki" goes to Zoya (a member's first name,
    key or title works);
  - a direct wake name from `[voice_app] wake_names` goes straight to its member, for
    example `wake_names = { mona = "assistant" }`. A member key not on the team yet is
    ignored, with a log line.

  Mishearings are tolerated (one letter off, common sound-alikes, `wake_extra_aliases`).
  A **double clap** (two sharp claps 0.2 to 0.8 s apart) opens a conversation with the Chief of Staff, like
  saying the name alone. It is pure local maths on the same chunks (no transcript, no cloud
  call); a single clap, steady noise, speech, and claps while the voice plays or the mic is
  muted are ignored. Settings: `clap_wake`, `clap_threshold` (16-bit peak, default 6000; the
  clap must also stand 6x above the room's noise floor) and `clap_window_s`.
- **Conversation (Gemini Live).** Native audio in and out, in the member's own persona and
  voice. Follow-ups need no wake word. It closes after 30 s of quiet.
- **Tools while speaking.** `ask_team` posts the request to the member through the normal
  command path (logged as channel `voice-app`, permission-checked) and speaks the real reply;
  `team_status`, `approvals_waiting` (read only) and `system_power`. Nothing can be approved
  or published by voice. `quit_app` stops everything, like Quit in the app: on "shut down",
  "quit" or "band karo completely" the voice asks once "Shut down everything, sir?" and calls
  it only after a yes in the next turn, saying "Shutting down, sir." first. On a Telegram call
  it refuses and points to the app.
- **Power OFF** (the header switch). The wake word is still heard; the refusal line is spoken
  and no live session opens.
- **Reliability.** Drops reconnect with the resumption handle; after three failures in a row
  that turn goes the team's own way and the reply is spoken by the service's voice.
- **Isolation.** The voice runs on its own thread inside the service. A crash is caught,
  logged and shown as an error on the mic icon; the service carries on. The next unmute
  starts the voice again.

### The mic icon and the screen colour

The mic button in the header (on every page) shows and controls the voice. It is listening
by default; a click mutes (the mic stream is closed entirely), another click unmutes. A short
line beside it says what is happening ("Listening for '<name>'", "Talking to Zoya", "Muted").

A soft glow around the edge of the window shows the state, easing over a quarter second:

| State | Colour |
|---|---|
| Listening | faint cyan `#00d4ff` |
| Wake word heard | brief amber flash `#ffb547` |
| Thinking / working | orange `#ff6b00` |
| Speaking | green `#20d98a`, pulsing with the voice |
| Muted | pink-red `#ff3366`; the office centrepiece and the mic icon turn pink-red too |
| Error / no microphone | red `#ff3355` |
| Assistant switched OFF | grey |

The state comes from `GET /api/voice/live` (`{state, muted, member, mic_ok, ...}`) and live
from the event stream as `voice.state` (never written to the event log). `POST /api/voice/live
{"muted": true|false}` mutes and unmutes. `POST /api/voice/live/talk {"member": "..."}` starts a
talk without the wake word: the Talk button beside the command bar in the app window. It answers
409 with the reason while the voice is muted, off, in do not disturb or already in a talk.

## The app window

    python run.py app                 open the dashboard in its own window
    python run.py app --install       desktop icon + Start menu / applications entry + open at login
    python run.py app --uninstall     remove them all

- It loads `http://127.0.0.1:<port>`. If the service is not up yet it shows "Starting…" and
  tries again every 2 seconds.
- One window at a time: opening the icon again brings the open window to the front.
- `--install` also removes what the old separate voice app installed ("<name> Voice"
  shortcuts) and the old browser window opener in the Windows Startup folder.
- Size: `[app] window_width`, `window_height` in config.toml. The title is the assistant name.

Per OS, `--install` writes:

- **Windows:** shortcuts in the Startup folder, on the Desktop (the real Desktop folder, even
  when OneDrive moved it) and in the Start menu, with the app icon. The window uses Edge
  WebView2, which Windows 10 and 11 already have.
- **Ubuntu / Linux:** `~/.config/autostart/<name>.desktop`, the same on the desktop
  (executable, marked trusted where `gio` exists) and in `~/.local/share/applications`. The
  window uses GTK (`sudo apt install python3-gi gir1.2-webkit2-4.1`) or Qt.
- **macOS:** `~/Library/LaunchAgents/local.aos.<name>.plist` and a small `.app` on the Desktop
  and in `~/Applications`. The window uses WKWebView.

## Setup

1. Keys, once, into the OS credential store:

       python run.py --set-secret gemini_api_key
       python run.py --set-secret groq_api_key

2. The window needs pywebview (the service never does):

       .venv\Scripts\python -m pip install -e ".[app]"        (Windows)
       .venv/bin/python -m pip install -e ".[app]"            (Linux, macOS)

3. Restart the service so the voice starts, then `python run.py app --install`.

Per OS for the voice:

- **Windows:** nothing extra; PortAudio comes with `sounddevice`.
- **Ubuntu / Linux:** PortAudio is a system library: `sudo apt install libportaudio2`. Without
  it the mic icon shows the error with that command, and the service carries on.
- **macOS:** the first run asks for microphone access for the terminal running the service;
  allow it in System Settings > Privacy & Security > Microphone.

## Settings: `[voice_app]` in config.toml

| Setting | Default | Meaning |
|---|---|---|
| `enabled` | true | the voice starts with the service; false: its modules are never loaded |
| `start_muted` | false | start with the mic closed |
| `live_model` | `models/gemini-3.1-flash-live-preview` | the `models/` prefix is required |
| `follow_up_s` | 15 | after a reply, go on without the name for this long (5-60) |
| `follow_up_sound` | true | a soft sound when that time is over |
| `idle_close_s` | unset | the older name of the same wait; if written, it wins over `follow_up_s` |
| `quiet_hours` | `""` | e.g. `23:00-07:00`: wake still works, nothing unasked, softer |
| `vad_threshold` | 500 | mic loudness (16-bit RMS) that counts as speech |
| `barge_threshold` | 2500 | loudness that counts as really speaking over the echo tail |
| `echo_tail_s` | 0.25 | kept after playback on top of the measured output latency |
| `barge_in` | `"auto"` | speaking over the voice interrupts it: `"auto"` (only with echo cancellation), true, false |
| `interrupt_level` | 700 | echo-cancelled loudness that counts as speaking over the voice |
| `proactive_audio` | true | the live model ignores speech not addressed to it |
| `voices.<member>` | Charon, Puck, Kore, Aoede, Leda | prebuilt live voice per member key (any key) |
| `wake_names` | `{}` | direct wake names, name -> member key |
| `wake_extra_aliases` | `[]` | other spellings the transcript may give the name |
| `api_base` | `http://127.0.0.1:8420` | the service's own API, which the team tools call |
| `debug_audio` | false | logs what each wake check heard; audio is never written to disk |

## Talking

- After a reply, go on without the name until the follow-up time is over.
- Speak over the voice to interrupt it. "Stop", "ruko", "bas" or "chup" alone silences it and
  keeps the talk open. "Emergency stop" also cancels the running tool and switches the whole
  system off; turn it on again from the header. It also works during do not disturb, said with
  the name ("<name>, emergency stop"); there it needs the transcription (Groq) key, because the
  words cannot be read without it.
- A spoken "yes" never approves anything.
- Without a Groq key the local wake word and talking work; "I'm back" after do not disturb and
  the typed-out fallback do not.
- Check echo cancellation on this computer (voice muted): `python run.py voice-test --echo`.
- Settings > Voice has interruption, follow-up time, sounds, quiet hours and a mic test.

## The personal assistant's manner

- Three modes: Companion (default), Professional ("sir") and Quiet (one short sentence, nothing
  unasked). Say "be professional", "quiet mode" or "be yourself" (also in chat), or use
  Settings > Mona. "Stop flirting" turns the flirting off until "be yourself".
- Professional is used by itself on calls and in anything written for other people. A switch
  for an unknown speaker is ready in the code but speaker recognition does not drive it yet.
- Greetings on your return after 45 minutes away are off until you turn them on; never in the
  quiet hours, do not disturb, a talk, a call, quiet mode or while muted.
- **The camera** (`camera = true`, on by default) stays open while the service runs, so the personal
  assistant can see him in a desk talk. The camera icon in the top bar turns it off at once and is
  remembered. Only the newest picture is held, in memory; it is never saved and never used to
  recognise anybody. Pictures go to the live voice model (Gemini) only during a talk with her, one
  every 2 seconds; other members and phone calls get none. With no camera it looks again each minute.
- A camera greeting is not built; the rule it would have to pass is off.

## A wake word in your own voice

The detector was trained on English speech and can miss a name said in another accent. A name in
`[voice_app] wake_names` can also be matched against your own recordings of it:
`python run.py voice-test --learn <name>` (voice muted), then restart. They stay on this computer
in one encrypted file, only serve the wake word, and are deleted in Settings > Voice or with
`--forget <name>`. Each computer needs its own.

## A silent microphone

A constant offset some USB mics add, and mains hum (50/60 Hz), are removed before anything measures a level. When the mic
is open but nothing comes in for 20 seconds, the header and Settings > Voice say so; the mic is
not reopened or swapped by itself.

## Privacy and resources

- No audio is saved, except your own recordings of a wake word if you make them. Audio leaves the PC only as speech segments for the wake check and
  during an open conversation. Muted means the mic stream is closed.
- No local AI model. Idle is the loudness check plus a transcript per speech segment; the
  live session and the speaker stream exist only during a conversation. The level updates
  (about ten a second) are sent only while the voice speaks.

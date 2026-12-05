---
title: 'Jarvis: hands-free voice — say the wake word (and a team member''s name), speak, and hear the answer'
type: 'feature'
created: '2026-12-05'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\prds\prd-jarvis-intelligence-platform-2026-12-05.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner has connected a microphone and speaker. He wants to talk to the assistant and any team member without typing (2026-12-05). He wants it always listening for the wake word:
- "<assistant name> …" goes to the CEO;
- "<assistant name> team Zoya …" or "<assistant name> team Dev …" goes to that member.

Each answers in its own voice. Today voice is push-to-talk only. The mic opens on a button press (`frontend/src/components/CommandBar.tsx` record, around line 344). Spoken replies are an opt-in toggle. There is no wake word and no hands-free loop. PRD §18 and J-25 allow continuous listening only when the owner has configured and approved it. The owner is now asking for exactly that, so it becomes an explicit opt-in switch that is off by default.

**Approach:** Hands-free mode runs in the open Jarvis web app (the lightest option: no new backend process, no local AI model, PRD §25 item 15).
- When the owner turns on "Hands-free" (a header mic toggle with a clear "listening" indicator), the browser's continuous speech recognition runs and watches the transcript for the wake word. The wake word is the configured assistant name (`settings.agent_name`, already served to the UI), never hardcoded. Recognition restarts by itself when it ends.
- **Routing after the wake word:**
  - "<name> team <member>" picks that member by first name, key or title word, using the same matching as `/model`.
  - "<name>" alone, or followed by anything else, goes to the CEO.
- **The command:** the words after the wake word (and the member) in the same utterance are the command. If nothing follows, a short chime plays and the next utterance (up to 8 s of silence) is taken as the command.
- **Sending:** the command goes through the existing send path (`sendCommand(text, member)`), exactly as if typed. It is shown in the chat as the owner's line.
- **Spoken reply:** forced on for replies to hands-free commands, using the existing TTS (`speakAudio`, ElevenLabs primary with Magpie fallback) and each member's own voice. Recognition is paused while a reply plays, so the assistant never hears itself, and resumes after.
- **"Stop" / "ruko" / "bas"** while a reply plays stops playback.

Owner decisions (2026-12-05): always-on listening wanted (opt-in), wake word = assistant name, "team <member>" addressing, voice replies; light on resources.

## Boundaries & Constraints

**Always:**
- **Off by default.** The setting is remembered per browser (localStorage). A visible indicator shows whenever the mic is live: a pulsing mic icon in the header with the tooltip "Listening for '<name>'". One click turns it off. It stops when the owner turns it off or closes the tab. It pauses while the tab is hidden, and resumes when visible if it was on.
- **Wake word from config.** Matching ignores case and tolerates common mishearings: Levenshtein ≤ 1 on the name, plus a small alias list derived from the name, such as "jarves" and "jarvas" for a name like Jarvis. The derivation is generic, not hardcoded to one name.
- **Member matching:** first name, key or title word (dev/cto/engineer, ananya/qa, meera/manager, zoya/producer/video), with the same tolerance. An unknown member gets the spoken reply "I didn't catch who — say team and a name", and nothing is sent.
- **Language:** recognition language follows the existing voice language setting (en-IN default; Hindi when chosen), so Hinglish commands transcribe acceptably.
- **Resources:** recognition runs only while hands-free is on. No audio is stored. Between utterances nothing is sent to Jarvis's backend: only a matched command is sent.
- **Browsers without continuous speech recognition** (non-Chromium): the toggle is disabled with the tooltip "Hands-free needs Chrome or Edge".
- **Respects ON/OFF:** when the system is OFF, a spoken command gets the same refusal line, spoken.

**Never:**
- Never record or upload audio while hands-free is off. Never send speech that did not start with the wake word. No local AI model, no new backend thread or process.
- No git commits. Never write the assistant's name in source (it comes from config).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| CEO | "<name>, what's on my plate today?" | Sent to the CEO; reply shown and spoken | — |
| Member | "<name> team Zoya, make a reel for the jhumki" | Sent to Zoya; Zoya's reply spoken in her voice | — |
| Wake word only | "<name>" then a pause, then "kal ka plan batao" | Chime; the next utterance is sent to the CEO | 8 s silence: back to listening |
| Mishearing | "Jarves team Dev, check the build" | Matched; sent to Dev | — |
| No wake word | normal conversation in the room | Nothing sent | — |
| Unknown member | "<name> team Rahul …" | Spoken "I didn't catch who…" | Nothing sent |
| Echo | the reply is playing | Recognition paused; resumes after | — |
| Stop | "stop" or "bas" during a reply | Playback stops | — |
| Tab hidden | owner switches tab | Paused; resumes when visible | — |
| Unsupported browser | Firefox | Toggle disabled with the tooltip | — |
| System OFF | the switch is off | Refusal line spoken | — |

</frozen-after-approval>

## Code Map

- `frontend/src/components/CommandBar.tsx` (618 lines, already large): put hands-free logic in a new hook `frontend/src/lib/useHandsFree.ts` and a header toggle component `frontend/src/components/HandsFree.tsx`. Reuse `recogniser()`, `sendCommand`, `speakAudio` and `playAudio`, and the per-member voice if one exists (check how replies pick a voice). CommandBar should only need a small change, to expose its send and speak functions or an event.
- Pure helpers in `frontend/src/lib/wakeWord.ts`: `parseWake(transcript, name, members) -> {member, command} | null`, the alias derivation and the Levenshtein matching, tested in isolation.
- `frontend/src/app/Shell.tsx`: place the toggle next to the power switch.
- Backend: probably none. If per-member voices are not exposed to the UI, add them to an existing endpoint (`/api/voice` or similar). Keep it minimal.
- Tests: vitest for `parseWake` (every matrix row as text) and the hook state machine (with a fake recognition and fake audio).

## Tasks & Acceptance

**Execution:**
- [x] `wakeWord.ts` with its tests.
- [x] `useHandsFree` hook: continuous recognition, restart, pause on playback and on hidden tab, the 8 s follow-up window, stop words.
- [x] `HandsFree` toggle and indicator in the header; send via the existing path; forced spoken reply in the member's voice.
- [x] Respect the system OFF state.
- [x] Tests (vitest), plus `tsc` and the full vitest run.

**Acceptance Criteria:**
- Given hands-free on, when the owner says "<name> team Zoya, what are you working on?", then the message appears in Zoya's chat and her reply is spoken in her voice, with no typing or clicking.
- Given hands-free off, then the mic is never opened and no indicator shows.

## Implementation Notes

- Per-member voices did not exist anywhere (every reply used the saved voice). Added `[voice.members]` (member key to ElevenLabs voice id, seeded with ElevenLabs default voices: Brian, Alice, Laura, Jessica) and returned it as `members` from `GET /api/voice/profile`. The CEO keeps the saved voice. Every spoken reply now uses its member's voice, not only hands-free ones.
- The voice language was local state in CommandBar; it is now a shared store in `lib/voice.ts` (remembered per browser) so push-to-talk and hands-free follow the same choice.
- "Paused while a reply plays" is done as a fresh recognition session that acts only on stop words, then another fresh session after the reply, so the echo is dropped and "stop" still works.
- System OFF needs no special code: the backend answers with its refusal line, and replies to hands-free commands are read aloud.

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `cd frontend && npx tsc --noEmit && npx vitest run`: expected clean
- `.venv\Scripts\python.exe -m pytest -q`: expected all pass if the backend changed
- 2026-12-05 review: full pytest exit 0, ruff clean, mypy clean (344 files), vitest 291 passing (builder), frontend built. The four member voices were checked live on the owner's ElevenLabs account (all synthesise). Live from the 22:48 restart. Not yet tried with the real mic and speaker: owner to test in Chrome or Edge.

---
title: 'Jarvis: a live two-way voice conversation inside a Telegram call ("call me" → talk → it acts)'
type: 'feature'
created: '2026-12-06'
status: 'in-progress'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\implementation-artifacts\spec-jarvis-telegram-voice-and-calls.md'
  - 'D:\projects\jarvis\_bmad-output\implementation-artifacts\spec-jarvis-telegram-account-messaging.md'
  - 'D:\projects\jarvis\_bmad-output\implementation-artifacts\spec-jarvis-voice-in-app.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner (2026-12-06): "when I send 'call me' on Telegram, then Jarvis should call me and take the instructions on the call and perform the action accordingly."

What exists today:
- `telegram.call_owner` rings him from the assistant's own Telegram account (kurigram plus py-tgcalls 3.x, `adapters/channel/telegram_caller.py`). It only plays a fixed audio message.
- The in-service voice engine (`src/aos/voice_app`, Gemini Live `models/gemini-3.1-flash-live-preview`, `v1beta`, persona plus the tools `ask_team`, `set_reminder`, `team_status`, `approvals_waiting` and `system_power`, the spoken-style and claim rules) runs on the PC mic and speaker.

**Approach:** Bridge the call's audio to a Gemini Live conversation.
1. **Trigger:** "call me" (Telegram, app or voice) → `telegram.call_owner` with `live=true` (the default when he asks to be called with no fixed message). Reminder and escalation calls keep their fixed messages as today.
2. **The call:**
   - Place the private call with py-tgcalls using external (raw) audio: a `MediaStream` from external media/frames rather than a file.
   - Receive his audio frames through the incoming-frame update (stream frame handler). Resample 48 kHz to 16 kHz mono and feed them to a Live session as realtime input.
   - Take the Live session's 24 kHz output, resample to 48 kHz and send it as frames into the call.
   - **Verify the exact py-tgcalls 3.0.1 / ntgcalls 3.0.7 API in the installed package before coding** (frame send and receive for private calls). If private-call raw frames are not supported, fall back to recording his speech into short segments (a record stream to a file) and playing reply files: slower, but working. Report which path was used.
3. **The conversation:** the same engine logic as the desktop voice (persona, voice style, tools, claim rules, echo handling), with call audio in place of the PC mic and speaker.
   - Refactor the engine's audio input and output behind a small port, so the same conversation code drives both.
   - The person on the call is the CEO by default. "Mona" switches to Mona, the same as the wake names.
   - Opening line: "Yes sir, <name> here."
   - It ends when he hangs up, after 30 s of silence ("I'll be here if you need me, sir."), or after a hard cap of 15 minutes.
4. **Acting:** everything goes through the same tools, so approvals, permissions, budgets and the activity log apply. Approving by voice is still not allowed; he approves with "yes <id>" in Telegram.
5. **Logging:** call start and end, and each tool call, go to the activity log (`notify.call` with mode live; tool events as today).

Owner decisions (2026-12-06): "call me" on Telegram should call and take instructions in the call.

## Boundaries & Constraints

**Always:**
- Only the configured `call_target` is ever called; inbound calls from anyone else are ignored.
- At most one live call at a time. The call desk limits (6/hour, 30/day) and the ON/OFF switch apply.
- **Resources:** the Live session, the audio bridge and the call client exist only for the length of the call (light). No audio is stored.
- **Desktop voice:** the PC mic engine is paused (muted state "on a call") during a live Telegram call, so two sessions never answer at once, and resumes after.
- **Failures:** a Live connection failure during the call says "Sorry sir, I lost my connection, I'll message you instead", hangs up and sends a Telegram text. Any crash is caught and logged, and never takes the service down.

**Never:**
- Never approve or publish by voice. Never call anyone but the target. No recordings kept.
- No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Call me | Telegram "call me" | His phone rings within about 10 s; on answer: "Yes sir, <name> here." | Caller not set up: text explains |
| Instruction | "Remind me at 5 pm to call the CA" | `set_reminder` via Mona; spoken confirmation of the saved time | Not confirmed: says it couldn't confirm |
| Team work | "Ask Dev to check the bazaar build" | `ask_team` engineer; "Dev is on it" (or his result if quick) | — |
| Mona | "Mona, what's my day?" | Switches to Mona's voice and persona | — |
| Approval by voice | "approve the post" | Refuses; says to reply yes <id> in Telegram | — |
| Silence | 30 s quiet | Polite goodbye; hang up | — |
| He hangs up | call ends | Session closed; logged | — |
| Desktop voice | live call active | PC voice paused; resumes after | — |
| No raw frames | API lacks private-call frames | Fallback segment record and play path, logged | — |

</frozen-after-approval>

## Code Map

- `src/aos/voice_app/engine.py`, `conversation.py` and `audio.py`: put audio in and out behind a small `AudioPort` (mic frames in, speaker frames out, latency). The existing sounddevice ports stay for the desktop.
- New `src/aos/adapters/channel/telegram_live_call.py`: py-tgcalls private call with frame in and out (or the fallback), and resampling (stdlib `audioop` is gone in 3.13; use numpy if installed, else a simple linear resampler in pure Python, or an ffmpeg pipe).
- `src/aos/app/notification/call_owner_tool.py`: `live` mode. Routing of "call me" from Telegram, app and voice.
- `entrypoints/service/voice_wiring.py` and call wiring: build the call engine on demand; pause the desktop engine during a call.
- Tests: the engine with a fake AudioPort (the call conversation, the tools, silence end, the 15-minute cap, approve refusal, Mona switch) and the call adapter with fake pytgcalls. No real calls in tests.

## Tasks & Acceptance

**Execution:**
- [x] AudioPort refactor; live call adapter (verify the API first); call_owner live mode; wiring; tests; full gate.
- [ ] Live: I (the orchestrator) send "call me" from Telegram and test an instruction.

**Acceptance Criteria:**
- Given "call me" on Telegram, then his phone rings. On answering, he can say "remind me at 5 pm to call the CA", and a reminder exists afterwards, confirmed in the call.

## Implementation Notes

- **Audio path: raw frames, no fallback.** Checked in the installed py-tgcalls 3.0.1 / ntgcalls 3.0.7: `play(peer, MediaStream(ExternalMedia.AUDIO, AudioParameters(48000, 1)))` + `send_frame(peer, Device.MICROPHONE, pcm)` (10 ms frames, paced in real time, silence between replies) for our side; `record(peer, RecordStream(True, AudioParameters(48000, 1)))` delivers his side as `StreamFrames` (direction INCOMING) to an `add_handler` callback; `ChatUpdate` with LEFT_CALL = he hung up. Pure-Python resampling (no numpy): 48k→16k group average, 24k→48k linear. `adapters/channel/telegram_live_call.py` (`CallAudio`, `Bridge`, `Resampler`); `TelegramCaller.talk(start, ring_seconds)` shares the connect/ring code with `call`. Frame size and pacing were not yet run against a real call.
- `ports/audio.py` `AudioPort` (out: play/clear/playing/since_end_s/latency/level/play_wav; in: the engine's `feed`). `Parts.audio` replaces `speaker` + `play_wav`; the desktop `Speaker` is the PC port. `ports/caller.py`: `LiveTalk` (hear, hang_up, converse), `StartTalk`, `LiveCaller`.
- `voice_app/call_engine.py`: `CallEngine` (the LiveTalk) + `CallConversation` (opening "Yes sir, <name> here.", `CALL_STYLE` added to the instruction: no approvals on the call, reply yes <id> in Telegram; 30 s quiet or the 15-minute cap → goodbye line then end; 2 failed connections → `LOST_LINE` in the service's own voice into the call, end). Base `Conversation` gained `should_end()` and `max_failures` hooks. Mona switches via the existing wake names.
- `telegram.call_owner` gains `live`; now with no message is live (a message or live=false keeps the fixed-message call; later calls keep their message). `owner_ring(notifier, now, talks)`: live → `ChannelNotifier.talk_now` → `CallDesk.talk_once` (non-blocking line lock: one call at a time; same switch/limits; not placed/failed → voice note; logged `notify.call` mode live). No Gemini key → fixed-message call ("a live talk needs the Gemini key"). Asked while a call is on → refused.
- `entrypoints/service/live_call_wiring.py`: builds the call engine on answer (`voice_app.wiring.build_call`), `VoiceLive.hold_for_call()` (mic closed, shown muted "On a call"; unmute clicks are remembered, not applied) and `release_after_call()`; a lost line sends an IMPORTANT text ("Call dropped"). Start logged as `notify.call` (outcome talking, mode live).

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`, `ruff check src tests`, `mypy src`: expected clean

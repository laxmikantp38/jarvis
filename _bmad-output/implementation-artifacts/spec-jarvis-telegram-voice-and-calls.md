---
title: 'Jarvis: spoken Telegram voice messages on schedule, and real Telegram calls for reminders from Jarvis''s own account'
type: 'feature'
created: '2026-12-06'
status: 'in-progress'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\prds\prd-jarvis-intelligence-platform-2026-12-05.md'
  - 'D:\projects\jarvis\_bmad-output\implementation-artifacts\spec-jarvis-mona-assistant.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner wants to hear from the assistant on Telegram (2026-12-06):
- **voice messages** for scheduled updates;
- for **reminders**, a real **Telegram call** to his phone.

A Telegram bot cannot place calls; only a user account can. The owner has a spare phone number for a second Telegram account dedicated to the assistant.

**Approach:** Two parts. Part B is switched off until its credentials exist.
- **Part A, voice messages (the current bot):**
  - A routine item or reminder can be marked `deliver = voice` (or `call`, see Part B).
  - At fire time the scheduler writes the spoken text (the item's body, phrased by the speaking member: Mona for personal routine, the CEO otherwise), synthesises it with the existing TTS (`/api/voice/speak` path: ElevenLabs member voice, Magpie fallback) as OGG/Opus, and sends it with the bot's `sendVoice` to the owner's chat. The text is sent as the caption.
  - The daily briefing ("what's my day", if scheduled) can be delivered the same way.
  - Settings `[telegram] voice_messages = true`.
- **Part B, calls (Jarvis's own Telegram account):** a small "caller" module using Pyrogram (MTProto user session) and py-tgcalls (private 1:1 calls).
  - At a reminder with `deliver = call`, the caller rings the owner's Telegram account. When he answers, it plays the reminder audio (the same TTS as above, Mona's voice), pauses 2 s and plays it once more, then hangs up.
  - If he doesn't answer within 30 s, or declines: send the voice message (Part A) and retry the call once after 5 minutes. Then stop, and note it in the activity log.
  - Credentials, all in the keyring, never in files: `telegram_caller_api_id`, `telegram_caller_api_hash`, and the session string `telegram_caller_session`, created by a one-time login.
  - The target is the owner's username, under `[telegram_caller] call_target`.
  - A one-time login command, `run.py telegram-login`, asks for the code Telegram sends to the spare number and stores the session string in the keyring.
  - The caller runs inside the service only when `[telegram_caller] enabled = true` and the credentials exist; otherwise reminders fall back to voice messages. It connects on demand, for a call, and disconnects after, so nothing stays connected at idle (light).
  - **Later (not this spec):** a live two-way conversation in the call.

Owner decisions (2026-12-06): voice messages yes; calls for reminders; spare number available.

## Boundaries & Constraints

**Always:**
- Respect the ON/OFF switch: when OFF, no voice messages or calls (they are held by the notifier like other outgoing messages, and delivered on ON for messages; a missed call becomes a voice message on ON).
- Respect quiet hours: if the existing notifier has quiet hours, calls only for CRITICAL items (the wake alarm is CRITICAL); the rest go as voice messages after quiet hours end.
- Rate limits: at most 6 calls an hour and 30 a day (settings), to protect the user account from Telegram limits.
- The caller only calls `call_target`, never anyone else, and reads no chats.
- Every call and voice message is logged (`tool.ran`-style event `notify.voice` / `notify.call` with the outcome: answered, missed, declined, or failed with the reason).

**Never:**
- Never store the session or api_hash in files or logs. Never call any number other than the configured target. No group calls.
- No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Voice reminder | routine item deliver=voice fires | Voice note in Mona's voice, with caption | TTS fails: text message instead |
| Call reminder answered | deliver=call, the owner answers | Reminder audio plays twice; hang up; logged "answered" | — |
| Missed call | no answer in 30 s | Voice note sent; retry the call in 5 min; then stop | — |
| No credentials | caller not set up | deliver=call falls back to a voice note | Log "caller not set up" once |
| OFF | switch off | Held; on ON, delivered as voice notes | — |
| Quiet hours | 23:00, non-critical | Voice note after quiet hours | — |
| Rate limit | 7th call in an hour | Voice note instead | Logged |
| Login | `run.py telegram-login` | Asks for the code, stores the session in the keyring | Wrong code: asks again (3 tries) |

</frozen-after-approval>

## Code Map

- **Part A:**
  - the scheduler and notifier delivery (`app/scheduling/scheduler.py`, `adapters/notification/channel_notifier.py`, `adapters/channel/telegram_channel.py`): a voice delivery path using `sendVoice` (python-telegram-bot);
  - TTS to OGG/Opus (the existing `ffmpeg_tools` can convert);
  - routine items gain `deliver` (text | voice | call). The trigger model already has a notification class: add a field with migration `0029` (additive; check the latest number at build time) and expose it in the alarm form and API and in Mona's `routine.add` and `routine.change` tools.
- **Part B:**
  - new `src/aos/adapters/channel/telegram_caller.py` (Pyrogram and py-tgcalls, imported lazily), using the keyring secret store;
  - a `run.py telegram-login` subcommand (run.py is at the line cap: route it through an existing CLI module);
  - settings `[telegram_caller] enabled, call_target, max_per_hour=6, max_per_day=30, ring_seconds=30, retry_after_min=5`.
- **Tests:** Part A with a fake bot and fake TTS. Part B with a fake caller (answered, missed, declined, failed), the rate limiter, the fallbacks, and the OFF and quiet-hours rules. No real Telegram in tests.

## Tasks & Acceptance

**Execution:**
- [x] Part A voice delivery, the `deliver` field and migration, the alarm form field, and Mona's tools.
- [x] Part B caller module, login command, rules and fallbacks.
- [x] Tests; full gate.
- [ ] Live: I (the orchestrator) test voice notes now, and calls once the owner gives the credentials and installs the libraries.

**Acceptance Criteria:**
- Given a reminder at 17:00 with deliver=voice, then a voice note in Mona's voice arrives in the owner's Telegram at 17:00.
- Given deliver=call with credentials set up, then the owner's Telegram rings at the time and answering plays the reminder. Missing it brings a voice note and one retry.

## Implementation Notes

- `Trigger.deliver` (`Delivery` text|voice|call), column `trigger.deliver` (migration `0029_trigger_deliver`, default `text`). The legacy `telegram-voice` channel (text then a voice copy) is unchanged; `deliver=voice` is the new single voice note with the text as caption.
- Spoken words are fixed wording, not a model call (the scheduler and notifier never call one): `domain/notification/spoken.py` (her lines open with "Sir, a reminder:"; late ones "Sir, this was due earlier:"). Every trigger is spoken by `assistant` (her ElevenLabs voice from `[voice.members]`, Magpie fallback through the service's own TTS, WAV -> OGG/Opus with ffmpeg).
- `adapters/notification/voice_delivery.py`: `VoiceCourier` (voice note off-thread, text on any failure, `notify.voice`) and `CallDesk` (one call at a time, `CallBudget` 6/h 30/day in memory, voice note + one retry after `retry_after_min` on missed/declined, voice note only on failed or not placed, `notify.call`). The notifier turns any call it holds (switched off, quiet hours, a mode) or that is late into a voice note; in quiet hours only a CRITICAL call rings; a retry re-checks off/quiet/limits and is skipped (logged) if blocked.
- A critical wake with `deliver=call` rings on the escalation's first step; later steps stay text. An answered call does not yet acknowledge the escalation.
- `adapters/channel/telegram_caller.py`: kurigram (pyrogram API) + py-tgcalls, imported lazily, connected per call (`Client(session_string=..., in_memory=True)`, `PyTgCalls.start()`, `play(user_id, MediaStream(path))` under `wait_for(ring_seconds)`, play again after 2 s, `leave_call`, `client.stop()`). Declined is recognised by the exception class name (declined/busy/discarded/rejected). Not run against the real libraries yet.
- `run.py telegram-login` -> `entrypoints/cli/telegram_login.py`; credentials only in the keyring (`telegram_caller_api_id`, `telegram_caller_api_hash`, `telegram_caller_session`).
- Settings: `[telegram] voice_messages = true`; `[telegram_caller] enabled=false, call_target="", max_per_hour=6, max_per_day=30, ring_seconds=30, retry_after_min=5`. The owner's call target is `laxmikantp38` (config.toml, set by the orchestrator).

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`, `ruff check src tests`, `mypy src`: expected clean

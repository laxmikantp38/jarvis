---
title: 'JARVIS 2.0 phase 3: natural conversation (interrupt, echo, follow-ups, stop)'
type: 'feature'
created: '2026-12-27'
status: 'approved'
baseline_commit: 'c8c2b23 plus the uncommitted phase 1 and 2 work'
---

## Intent
One call, then a normal conversation: no repeated name, he can talk over the voice and it stops, it never answers itself, and
"yes / no / stop / continue / cancel" mean the thing just discussed. Today the mic is closed while the voice plays
(`barge_in = false`), because there is no echo cancellation.

## Behaviour
- **Echo cancellation and noise suppression** (`voice_app/echo.py`): `pywebrtc-audio` 0.2.0 (installed; `AudioProcessor`, AEC3 +
  NS + high-pass) on the 16 kHz mic stream. The far-end signal is what `Speaker._fill` really played (24 kHz, resampled to
  16 kHz, zeros when silent), aligned by time with `stream_delay_ms` from the measured latencies. 10 ms frames; 1024-sample chunks
  need a carry buffer. One lock or one owning thread: the object is not thread-safe. If the package is missing or fails, fall
  back to today's half-duplex gate and say so in the state; never crash the voice.
- **Interruption:** with working AEC, his speech over the voice stops playback within 300 ms (local decision: cleaned level plus
  speech probability for about 150 ms, not one loud sound), clears the buffer, drops late audio of the interrupted turn, and the live
  session gets his words from their start (small pre-roll). A cough, click or the voice's own echo must not interrupt. Settings:
  `barge_in = "auto"` (on only with AEC) | true | false; the old boolean values keep working.
- **Follow-up window:** `follow_up_s` default 15 (5-60) after a reply; extended while he speaks, while a tool runs and while the
  voice plays. Replaces the 30 s idle close for desk talks; an explicitly configured `idle_close_s` is still honoured.
  When it ends: a short soft closing sound (setting), then the wake word is needed again.
- **States** shown to the app: Idle, Activated, Listening, Processing, Executing, Responding, Follow-up, Sleeping (do not disturb).
  Map onto the existing `State`; keep the old API values working for the current interface, with an added field if needed.
- **Contextual follow-ups:** the instruction and a small structured `last_action` note (tool, target, status, time; no page
  text) let "yes", "no", "do it", "cancel", "open that", "another one", "close it", "continue", "stop" refer to the last thing. Unclear = one
  short question, not a guess. **A spoken yes never grants an approval**: approvals stay with the existing channels.
- **Stop words handled locally, at once:** "stop", "ruko", "bas", "chup" and the like alone in a turn stop the voice immediately and keep
  the talk open. "Emergency stop" (alone, or with the name) stops the voice, cancels the running tool where it can be
  cancelled, and calls the service's existing global off. Turning it on again is done by hand. A sentence that only
  contains the word ("stop the music") goes to the model as usual.
- **Switching by name** keeps context: the new member gets a short summary of the last turns. Only one member speaks.
- **Quiet hours:** `[voice_app] quiet_hours = "23:00-07:00"` (empty = off, the default): wake still works, no unprompted speech,
  lower volume.
- **Voice settings in the interface:** extend the phase 2 Voice section with interruption, follow-up time, wake sound, quiet hours,
  and a mic self-test (level meter, no recording).

## Limits
Never commit, push, git stash / checkout / reset, start the service, or change config.toml or secrets. Raw audio is never stored or
logged. Calls (`call_engine.py`) keep their behaviour. Keep `test_spoken_reminder.py` and `test_voice_engine.py` passing. No
assistant name in source. Do not edit `platforms/mac` or `linux`. Files under 500 lines (split `conversation.py`, now 488).
Pin the new dependency in `pyproject.toml` and `requirements.txt`. Target: under 5% of one core extra during a talk, nothing while idle.
Another builder owns `adapters/browser/`, `app/execution/` and `[browser]` settings: do not edit those.

## Tests
- Unit tests with fakes: each state change, follow-up timer and its extensions, stop words against sentences containing them,
  emergency stop, late audio dropped, AEC missing, old boolean setting, switch keeps context, no approval granted by voice.
- Offline audio test with generated speech: far-end speech plus delayed, attenuated echo at 60, 120 and 200 ms; report echo reduction
  in dB, and interruption hits and false interruptions with and without his voice mixed in, plus processing time per second.
- `run.py voice-test --echo`: plays a phrase on the speaker and measures the real echo reduction and delay through the mic; audio in
  memory only. Write it, but do not run it on the real devices; the reviewer will.

---
title: 'JARVIS 2.0 phase 1: any computer can be the main one, one active at a time; new titles'
type: 'feature'
created: '2026-12-27'
status: 'approved'
baseline_commit: '7dfa85f'
---

## Intent
The owner runs the assistant on several computers and wants any of them to be the main one (approved
2026-12-27). Today two running copies fight over one Telegram bot (about 4,900 Conflict errors in 14 days) and
could each publish or send plans. Exactly one copy may be ACTIVE. The others are STANDBY.

Each computer keeps its own database until phase 8. Say so in the docs and in the takeover confirmation.

## Behaviour
- **Roles:** `active`, `standby`, `checking`. A small module in `src/aos/app/system/` (pure logic, injected probe,
  clock and state file), plus an adapter for the probe. Wired in the host without growing files over 500 lines.
- **Standby means:** no bot polling, no lifecycle messages to Telegram, no scheduler firings, automations, marketing
  autopilot, Chiku inbox, publish sweep, escalation, queue dispatch or social calls that write. Publishing is
  refused at the executor/publisher level too, with a clear reason, not only by not ticking. The interface, voice,
  direct chat and local desktop tools keep working. Reuse the existing power/hold mechanisms where they fit;
  do not mark missed work as done, and do not flood on promotion (use the existing catch-up rules).
- **Probe:** a long-poll `getUpdates` (about 20 s) that never confirms an offset, so no message is lost. A new
  getUpdates kicks out an older one, the running copy retries at once and the probe then gets 409. So 409 = another
  copy is active; an empty answer after the full wait = nobody is. An early answer with updates is
  inconclusive: probe again. Never log the token or a URL containing it.
- **Start:** probe with a random delay before polling. 409 → standby. Free → active.
- **Standby re-checks** every 5 minutes with jitter and promotes itself when two probes in a row are free.
- **Take over:** an owner action ("Make this the main computer"). The claimer polls and does not yield for 3 minutes.
  An active copy that sees unbroken Conflict for 45 s steps down to standby by itself. One Conflict (a probe) must
  not demote it, nor log an error with a traceback: log conflicts once per episode.
- **Offline or no Telegram configured:** keep the last known role (first run: active), so local alarms still ring;
  probe when the network is back.
- `[system] role = "auto"` (default) | "active" | "standby" in settings and config.example.toml.
- Role changes go on the event bus and the activity log. One short Telegram message on takeover, naming the computer.
- API: `GET /api/system/role`, `POST /api/system/role/take-over` (same-origin guard as the others). Header shows
  "Main computer" or "Standby", with the takeover button and a confirmation. Follow the existing style.
- Capability report: `run.py --check` and the health report list, per computer, what works (click/read, microphone,
  camera present, ffprobe, tailscale, calls) through `aos.platforms`, the same function name in all three folders.
  Detection only; nothing is opened or recorded.

## Titles
- The owner is "Owner & CEO". The `chief` member's title becomes "Chief of Staff"; same duties, tools, key, voice.
  Update personas, briefs, voice text, interface and docs wherever the assistant is called the CEO. Colleagues call the
  assistant "the Chief of Staff" where they said "the CEO". Kabir stays a peer. Do not change Mona's personality (phase 5).
- Old spoken or typed forms ("ceo") may still address the assistant only where that was a routing alias.

## Also
Fix the date-dependent test `test_chiku_api.py::test_jobs_list_shape_and_order` (fixed clock, not a looser assert).

## Limits
Never commit, push, start the service, call Telegram for real, or change config.toml, publish_mode or secrets. No
assistant name in source (test_naming_rule). No Mac or Linux behaviour change beyond the new capability function. Another
builder is working in `src/aos/voice_app/`, `voice_wiring.py`, `VoiceAppSettings`, `pyproject.toml`, `requirements.txt`
and the Settings page at the same time: do not edit those except title wording in `voice_app/`, which you hand over in
your report instead. Re-read shared files (`settings.py`, `config.example.toml`) just before a small edit.

## Tests
Role logic with fake probe and clock: start free, start taken, two simultaneous starts end with one active, single
conflict ignored, sustained conflict steps down, claim, promotion, offline, publish refused in standby, probe never
confirms an offset, token never logged.

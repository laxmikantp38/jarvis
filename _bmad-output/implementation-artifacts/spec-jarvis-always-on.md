---
title: 'Always-on: health endpoint, hang watchdog, start/crash/recovery messages, emergency stop and global pause (Phase 2)'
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

**Problem:** The PRD's Phase 2 ("Always-on") is not built. Without it:
- nothing reports whether the service is healthy or hung;
- the owner gets no message when the service starts, crashes or recovers;
- there is no single emergency stop or global pause that halts the scheduler, the marketing autopilot and the workers together.

The owner asked (2026-11-28/29) to "complete the rest of the functionality" while away; continuous run is pre-approved. The assistant's display name is configuration only. Never write it in source, docs, UI text or assets.

**Approach:** Add a health service and a watchdog thread, owner notifications on lifecycle events, and a persisted global pause/stop switch. Show them in the existing interface and Telegram. Reuse the existing scheduler, autopilot, team queue and notifier; do not rebuild them.

## Boundaries & Constraints

**Always:**
- **`GET /api/health`:**
  - Overall status (ok / degraded / down).
  - Uptime and version.
  - DB reachable.
  - Scheduler last tick age.
  - Worker queue size and the oldest running job's age.
  - Last model call result and age.
  - Telegram connected.
  - Disk free on the data drive.
  - Each item has ok/warn/fail and a short reason. The endpoint is read-only.
- **Watchdog:** a daemon thread checks every 30 s.
  - **Scheduler stalled:** if the tick is older than 3 minutes, log, notify the owner once, and restart the scheduler loop if it is safe.
  - **Job hung:** a job in progress with no progress or event for longer than its deadline, or 30 minutes by default, is marked as stalled and the owner is notified once per job. It is never killed automatically.
  - **Low disk:** under 2 GB, notify once.
  - Notifications go through the existing notifier and policy. They are deduplicated and never repeated more than once per hour per issue.
- **Lifecycle messages to the owner** (Telegram via the existing channel, plus in-app):
  - "<name> started (v…)" on start.
  - On start after an unclean shutdown, detected by a run marker file that a clean stop removes: "Recovered after an unexpected stop at <time>; N jobs resumed."
  - On a clean stop, a stopped message only when sending is possible within 2 s.
  - Crash detection must not depend on the crashing process.
- **Global pause:** `POST /api/system/pause` and `/resume`, guarded.
  - Pause stops new scheduler firings (alarms still fire unless "pause alarms too" is chosen), stops autopilot runs, and stops workers picking new jobs.
  - Running jobs finish their current step and then park as paused, using the job engine's pause.
  - The state is persisted, so it survives restarts.
  - The top bar's "System Online" pill shows "Paused" in amber while paused.
  - Settings → System has the Pause/Resume button with confirmation.
  - Telegram `/pause` with no argument already pauses jobs. Make it the global pause and `/resume` its reverse; keep `/pause <id>` per job.
- **Emergency stop:** `POST /api/system/stop`, guarded and confirmed.
  - It does a global pause, then cancels every open top-level job (the existing `/stop` behaviour) and silences any ringing alarm.
  - Telegram `/stop` with no argument maps to it.
  - Log it in the audit.
- **Command Center System Health tile** uses `/api/health`: the share of ok checks, with failing items listed in the popover.
- **Tests:** pytest for health items, watchdog triggers (fake clock), deduplication, the unclean-start marker, pause persistence and effect on the scheduler, autopilot and workers, the stop flow, and the guards. Vitest for the paused pill and the Settings button. Fakes only: no real Telegram.
- **Database:** pause state may live in a small file or a settings row. A DB change must be an additive Alembic migration with a backup of `data/live/aos.db` first.
- Decision (owner, 2026-11-28/29): continuous run pre-approved.

**Never:**
- No automatic killing or deleting of jobs or data.
- No hard-coded product name.
- No git commits.
- No real messages sent in tests.

</frozen-after-approval>

## Verification

- `bash scripts/gate.sh` all green; `cd frontend && npx tsc --noEmit && npx vitest run` green.
- Live: restart; `/api/health` ok; pause → the pill shows Paused and the scheduler skips; resume.

## Implementation Notes

- **New modules:** `src/aos/app/system/` (`state`, `actions`, `health`, `watchdog`, `lifecycle`, `loop`) and `entrypoints/api/system_api.py`.
- **Pause state:** kept in `data/<env>/state/system.json`. No schema change.
- **Changed:** the scheduler (`may_fire`), the autopilot (`paused`), queue dispatch gating, and Telegram's bare `/pause`, `/resume` and `/stop`, which are now global.
- **Frontend:** a `StatusPill` (amber "Paused"), Settings → System `SystemControl`, and the Health tile now reads `/api/health`.
- **Verified live 2026-11-29:**
  - `/api/health` reports ok, with 6 checks: database, scheduler tick 3 s, workers, model, Telegram connected, disk 41 GB.
  - Pause turned the overview and health to paused and the pill to "Paused"; resume cleared it.
  - A cross-origin pause was refused with 403.
  - Gate green; Vitest 132.

## Review Triage Log

- **Patched (all 12):**
  - Watchdog throttle and repeat-stall, disk flapping, and the "every tick is failing" diagnosis.
  - Resume ticks the scheduler instead of `catch_up`, so held reminders are not dropped.
  - Locks in `ChannelNotifier` and `Waking`; pause, resume and stop serialised.
  - `pause_alarms` kept across pauses.
  - State file: `TypeError` caught, `fsync`.
  - No loop restart during shutdown.
  - Windows clean stop: `SIGBREAK` and the console control handler, with a boot-time fallback that reports "Started after the computer was off".
  - Chat resume key.
  - Stalled-job keys pruned.
  - `waking.tick` skipped while alarms are paused.
- **Deferred:** confirm on a real PC shutdown that the clean-stop path fires under the hidden VBS loop (the boot-time fallback covers it otherwise).

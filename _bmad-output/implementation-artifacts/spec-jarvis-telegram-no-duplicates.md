---
title: 'Jarvis: no duplicate Telegram cards or replies after a restart'
type: 'bugfix'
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

**Problem:** The owner gets the same Telegram message several times. Evidence from 2026-12-04 07:10 UTC: on restart, `Recovery._recover` failed and auto-retried four chief jobs from 2026-12-03 that were parked in `waiting_approval`. Each retry read the latest shared chat and asked the same `shell.run git pull`, which produced five identical "Run a command on your PC?" cards (approval_request 469326af, 151b14d6, 44201a27, 4341133d and 56795f62, all with fingerprint 450446451242). The service restarts often, so this keeps happening. Inbound Telegram updates also have no idempotency record (PRD §16, J-22).

**Approach:** A restart no longer re-runs jobs that were waiting on the owner. It closes them, withdraws their approvals, and reports them once. Interrupted running jobs are retried only while they are recent. Inbound messages get a persisted processed-record keyed on channel and external id, so one update is handled once.

## Boundaries & Constraints

**Always:** Keep the existing retry-as-new-attempt design for running jobs (`retry_of`, executor duplicate guard). Withdraw approvals of every job that is closed. The migration only adds things; existing rows stay. One owner-facing summary per start, folded into the existing lifecycle "recovered" notice, never one message per job.

**Never:** No change to how approvals are granted or spent. No change to python-telegram-bot polling settings beyond what idempotency needs. No git commits. Never write the assistant's name in source (AD-9; the naming test enforces it).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Parked job at restart | job `waiting_approval` or `waiting_input` | Job failed with reason "closed by a restart while waiting for you"; approvals withdrawn; no retry; counted in the start notice | Withdraw failure is logged; the job still closes |
| Recent running job | `in_progress`/`planning`/`under_review`, created < 6 h ago, attempt within limit | Retried as today | — |
| Stale running job | same statuses, created ≥ 6 h ago | Failed "interrupted by a restart", not retried, counted | — |
| Same update twice | Telegram message_id or callback id already recorded for `telegram` | Intake not called; debug log only | Record insert race: the unique key decides, and the loser skips |
| Empty external id | CLI message with `external_id=""` | Never deduplicated | — |
| Old records | rows older than 14 days | Pruned at start | Prune failure logged and ignored |

</frozen-after-approval>

## Code Map

- `src/aos/app/team/recovery.py` -- `_recover` builds `cut` from every open status except ASSIGNED/PAUSED/CREATED and retries via `_interrupted`. The change goes here.
- `src/aos/app/team/queue.py:415` -- `_withdraw` (reuse it).
- `src/aos/app/team/shared.py:56` and `src/aos/adapters/system/settings.py:206` -- `auto_retry_attempts`. Add `retry_within_hours: int = 6` next to it, with the same wiring in `entrypoints/service/team_wiring.py:291`.
- `src/aos/domain/team/job.py:29` -- `JobStatus`; the job's created time is on `Job`.
- `src/aos/entrypoints/service/host.py:263` -- `_on_inbound`, where every channel converges. Add the processed-record check here.
- `src/aos/app/system/` / lifecycle `on_start` (`host.py:258`) -- the "recovered" notice. Add closed and stale counts using `Recovery.recovered`-style attributes.
- `src/aos/adapters/persistence/sqlite/models.py`, `event_repository.py` (pattern) -- add the `inbound_message` model and a small repository, plus a port in `src/aos/ports/persistence/`.
- `migrations/versions/0018_conversation_kind.py` -- pattern for the new `0019_inbound_message.py`: table `inbound_message(channel str(24), external_id str(64), received_at datetime)` with a primary key on (channel, external_id).

## Tasks & Acceptance

**Execution:**
- [x] `migrations/versions/0019_inbound_message.py`, `models.py`, a new repository and port -- add the table with `seen_or_record(channel, external_id, at) -> bool` and `prune(before)`. Persisted, so a restart cannot replay an update.
- [x] `src/aos/entrypoints/service/host.py` -- call `seen_or_record` before `intake.handle`; skip when already seen or when the external id is empty; prune at start.
- [x] `src/aos/app/team/recovery.py` -- close parked jobs without retrying; retry running jobs only when younger than `retry_within_hours`; expose `closed_waiting` and `closed_stale` counts.
- [x] settings, shared and team_wiring -- add `retry_within_hours`.
- [x] lifecycle start notice -- add one line when either count is above 0, for example "2 jobs were waiting for your OK when I restarted; I closed them. Ask again if you still need them."
- [x] tests next to the existing recovery and host tests -- one per matrix row.

**Acceptance Criteria:**
- Given a job parked on approval before a restart, when the service starts, then no new approval card is sent for it and its old request is refused.
- Given the same Telegram update delivered twice, when both are processed, then intake runs once and one reply is sent.
- Given the live database, when migrated, then all existing rows are intact.

## Implementation Notes

- 2026-12-05: built by the builder agent; reviewed against a pre-build snapshot of src/ and migrations/ (the tree already held 205 uncommitted files, so a git diff would mix in earlier work).
- New: `migrations/versions/0019_inbound_message.py`, `inbound_repository.py`, `ports/persistence/inbound.py`. Changed: recovery.py, queue.py (counters), lifecycle.py (closing note), host.py (dedupe and prune), settings/shared/team_wiring (`retry_within_hours`), wiring.py and system_wiring.py.
- Checked: job `created_at` is always timezone-aware (`studio_repository._when`), so the age check cannot raise at startup.
- Gate: full pytest suite green, ruff clean, mypy clean (299 files). `scripts/gate.ps1` does not exist.
- Behaviour change: the closed-jobs line also appears after a clean restart, so the owner always hears it.
- Not done: live migration and the manual restart check. These need a backup of `data/live/aos.db` and a restart of the running service; waiting on the owner's go-ahead.

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q` -- expected: all pass
- `.venv\Scripts\python.exe -m ruff check src tests` and `-m mypy src` -- expected: clean
- `pwsh -File scripts\gate.ps1` if present -- expected: exit 0

**Manual checks:**
- Back up `data/live/aos.db` before migrating live. Restart the service with one parked job, and check that Telegram shows only the start notice with the closed count.

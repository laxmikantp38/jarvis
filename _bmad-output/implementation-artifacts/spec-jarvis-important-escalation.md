---
title: 'Jarvis: important approvals and tasks escalate — 3 reminders, then 3 Telegram calls 5 minutes apart'
type: 'feature'
created: '2026-12-06'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\implementation-artifacts\spec-jarvis-telegram-voice-and-calls.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner's rule (2026-12-06): when the assistant has something important for him (an important task result or an approval waiting on him), it first sends him a reminder. If he does not reply after 3 reminders, it calls him on Telegram 3 times, 5 minutes apart.

Today an approval request is sent once (Telegram card plus UI). Nothing follows up, so important items wait silently (44 approvals were waiting on 2026-12-06). The Telegram caller and voice-note delivery now exist (`adapters/channel/telegram_caller.py`, `adapters/notification/voice_delivery.py`, the call desk in `channel_notifier.py`).

**Approach:** An escalation tracker for **important** items.
- **What counts as important:**
  - an approval request at level L2 or higher;
  - any approval or job the owner or an employee flags `important`;
  - a top-level job that FAILED and is marked important.
- **Steps for each important item:**
  - **Reminders:** reminder 1 when the item is created (the existing card counts as reminder 1), reminder 2 after `reminder_gap_min` (default 5), reminder 3 after another gap. Each one is a short Telegram message naming the item, and the 3rd is a voice note in Mona's voice.
  - **Calls:** if there is still no reply after reminder 3 plus one gap, call 1 through the Telegram caller (Mona's voice reads what is waiting: "Sir, Dev needs your approval to push the bazaar fix."), then call 2 after 5 minutes and call 3 after another 5 minutes. Then stop and log "escalation exhausted".
- **Stopping:** the moment the owner acts on that item: approve, decline or request changes (any channel); a message reply to the reminder; or answering a call. Answering a call counts as "seen". The item stays pending, but calls stop and one final text says what is still waiting.
- **Driving it:** the scheduler's existing tick (no new thread). State is persisted, so a restart continues where it left off: a small table `escalation(item_kind, item_id, step, next_at, started_at, stopped_reason)`, migration `0030`, additive (check the latest number at build time).

Owner decisions (2026-12-06): 3 reminders, then 3 calls 5 minutes apart. Reminder gap set by the owner: 5 minutes (configurable).

## Boundaries & Constraints

**Always:**
- Respect the ON/OFF switch (paused while OFF; continues on ON from the current step).
- Respect quiet hours: reminders wait until quiet hours end; calls at night only for CRITICAL items.
- Respect the call desk limits (6/hour, 30/day). A blocked call becomes a voice note and the step advances.
- One escalation per item. Several important items waiting at once share calls: a single call reads up to 3 items ("Sir, three things need you: …"), so he is never called once per item.
- Settings `[escalation] enabled = true, reminder_gap_min = 5, reminders = 3, calls = 3, call_gap_min = 5`.
- Every step is logged (event `notify.escalation`, with the item, step, outcome).

**Never:**
- Never call for non-important items. Never approve anything on his behalf. Never exceed 3 calls per escalation.
- No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Approval L2 waits | no reply | Card (1), reminder at +5 (2), voice reminder at +10 (3), calls at +15, +20, +25, then stop | — |
| Owner approves after reminder 2 | approve | Escalation stops; no more reminders or calls | — |
| Answers call 1 | answered | Calls stop; one text lists what is waiting | — |
| Two important items | both waiting | Shared reminders and one call reading both | — |
| Night | 02:00, non-critical | Reminders and calls wait until quiet hours end | — |
| OFF | switch off | Paused; resumes on ON | — |
| Restart mid-escalation | service restarted | Continues from the stored step | — |
| Caller not set up | no session | Calls become voice notes | Logged |
| Not important | L1 approval | Today's behaviour (no escalation) | — |

</frozen-after-approval>

## Code Map

- New `src/aos/app/notification/escalation.py` (pure step logic: given the items and now, decide the actions) and a repository plus migration for its state.
- Hook into approval creation and decision (`app/execution/executor.py` announce, or the team's `_ask_him`) to start and stop. The scheduler tick in `entrypoints/service/host.py` advances it. Calls go through the existing call desk; messages and voice notes through the notifier.
- `important` flag: approvals at L2+ are important automatically. Add an optional `important` field on jobs and approvals if needed (in the same migration).
- Settings `[escalation]`; `config.example.toml`.
- Tests: the step timeline with a fake clock, stop on approve, stop on answered call, shared call for several items, quiet hours, OFF, restart, not important, and the caller fallback.

## Tasks & Acceptance

**Execution:**
- [x] escalation logic, state table and migration, hooks, tick.
- [x] tests; full gate.
- [ ] Live: I (the orchestrator) create a test L2 approval and watch the timeline with a short gap setting.

**Acceptance Criteria:**
- Given an L2 approval unanswered, then exactly 3 reminders and then 3 calls 5 minutes apart happen, and nothing after.
- Given the owner approves at any step, then nothing further is sent.

## Implementation Notes

- Pure steps: `app/notification/escalation.py` (`Rules`, `Escalation`, `next_step`, `plan`, wording). Step = steps done: 0 flagged (job still running), 1 = the card/report (reminder 1), 2 reminder, 3 voice reminder, 4-6 calls, then `stopped_reason = exhausted`. Gap after a reminder is `reminder_gap`, after a call `call_gap`.
- Service: `app/notification/escalator.py` (`Escalator.tick/flag/stop/replied/active`), driven by the host's tick only while not paused. Approvals are noticed on the tick (`approvals.pending()`, L2+, status pending), so every way an approval is asked is covered; no hook in the executor. A decision (approve, decline, request changes = decline, expiry, withdrawal) is seen on the next tick from the approval's status, before anything is sent.
- Shared: one reminder lists every due item; when a call is due, every item in its call phase is on it (up to 3 read, rest counted), never within `call_gap` of the last call.
- Rules: quiet hours/modes/switch via the new `ChannelNotifier.blocked_now`; non-critical items wait (do not advance). Sends via `ChannelNotifier.send_now` / `call_now` -> `CallDesk.ring_once` (one call, no retry; not placed or failed -> voice note, step counts; missed/declined -> nothing more). Answered -> every item on the call stops (`answered`) and one "still waiting" text goes. A reply whose quoted text contains an item id stops it (`replied`).
- Table `escalation` (migration `0030_escalation`) with the spec's columns plus `critical`. Jobs need no new column: a flag is an escalation row at step 0 that begins when the job finishes (completed or failed; cancelled stops it).
- Flags: owner `POST /api/escalations/{kind}/{id}` (`{"critical": true}` optional), `DELETE` to dismiss, `GET /api/escalations`; employees `team.important` (L1, flags the top-level job). No UI button yet.
- Spoken text drops `(id ...)` / `(job ...)` (domain/notification/spoken.py).

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`, `ruff check src tests`, `mypy src`: expected clean

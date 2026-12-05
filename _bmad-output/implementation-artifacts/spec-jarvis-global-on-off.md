---
title: 'Jarvis: one header switch, ON / PAUSING / OFF, that really stops autonomous work'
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

**Problem:** PRD §15 and J-23 ask for an ON / PAUSING / OFF control in the header. Today there is only paused or not paused (`app/system/actions.py`), and its control is buried in Settings (`frontend/src/pages/settings/SystemControl.tsx`; the header only shows `StatusPill` in `app/Shell.tsx:330`). A pause holds queued dispatch, the scheduler and the autopilot, but it leaves two gaps:
- model calls for direct chat still run;
- outgoing notifications are still released (`host.py:326`, `runtime.notifier.release_due()`).

Resume reports only how many jobs went back to the queue, not what was missed or failed.

**Approach:** Model the switch as three states over the existing pause:
- **ON:** today's not-paused.
- **PAUSING:** the switch is flipped and running jobs are finishing their current step. No new autonomous work starts. It becomes OFF by itself once no job is running.
- **OFF:** paused and idle. No scheduled firings, autopilot, queue dispatch or new AI requests from autonomous work, and no outgoing autonomous messages. Notifications are held, not dropped.

Direct owner chat while OFF is refused with a short line: "I'm switched off; turn me on from the header". The dashboard and manual admin pages still work.

Turning ON resumes the queue, releases held notifications, and reports what happened while OFF: scheduled firings skipped, jobs held, failures. A header toggle shows the state and changes it, with a confirm step for OFF.

Owner decisions (2026-12-05): continuous run pre-approved; light on resources.

## Boundaries & Constraints

**Always:**
- **Build on what exists:** `SystemState.paused` stays the persisted switch. PAUSING is derived (paused and at least one job running). Add no new persisted flag unless needed for the report window (store `off_since`).
- **Never cut work mid-step:** running jobs finish their current model or tool step and park (`_hold_running` exists). No database write is interrupted.
- **Gate model calls:** one check at the agent's model call (or the team's job start) refuses new AI requests while OFF for autonomous and queued work. Direct owner chat while OFF gets the refusal line without a model call.
- **Hold outgoing messages:** while OFF or PAUSING, autonomous notifications (reports, alerts, reminders) are held by the notifier and released on ON, oldest first, capped at the newest 20 with a "and N more" line. Replies to the owner's own manual actions in the UI still show.
- **Report on ON:** "While I was off (since HH:MM): N scheduled firings skipped (names), M jobs held, K failed." It is built from the event log and the job board, and sent once to the owner (UI and Telegram).
- **Header control:** a three-state pill in `Shell.tsx` showing ON (green), PAUSING (amber, with running count) or OFF (grey). Clicking opens a small menu: Turn off (confirm), Turn on, Emergency stop (confirm, existing). The existing Settings control stays and stays in sync.
- **API:** `GET /api/system/power` → `{state, since, running}`. `POST /api/system/power {state: "on"|"off"}`. Both reuse the existing pause and resume actions. The Telegram `/pause`, `/resume` and `/stop` commands keep working and map to the same states.

**Never:**
- Never delete data, memory or history. Never drop a held notification silently. No polling thread: the state is read where work acts, plus the UI's existing refresh.
- No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Turn off, idle | no running jobs | OFF at once; header grey | — |
| Turn off, busy | 2 jobs running | PAUSING (2) until they finish their step; then OFF | — |
| Scheduler while OFF | alarm or plan due | Skipped and recorded for the report | — |
| Chat while OFF | owner messages Meera | Refusal line, no model call | — |
| Notification while OFF | a report is ready | Held | Released on ON |
| Turn on | after 1 h off | Queue resumes; held messages released; report sent once | — |
| Telegram /pause | owner command | Same as Turn off | — |
| Emergency stop | confirm | Existing stop; state OFF | — |

</frozen-after-approval>

## Code Map

- `src/aos/app/system/actions.py` and `src/aos/app/system/state.py`:
  - `power()` derives the state from paused plus the running count;
  - `off_since` is stored;
  - resume builds the missed-work report.
- `src/aos/entrypoints/service/host.py` (around lines 316–326): hold `notifier.release_due()` while paused; record skipped scheduler firings.
- The notifier (`adapters/notification/channel_notifier.py`, `rate_limited.py`): hold and release.
- The team job start or `queue.py` dispatch: already held by pause; confirm. Direct chat path (the router or team conversation): the OFF refusal line. Avoid growing team.py (500-line cap); use a small helper.
- `src/aos/entrypoints/api/system_api.py`: the power endpoints.
- `frontend/src/app/Shell.tsx`: the header pill and menu, with a new small component `PowerSwitch.tsx`. Keep the existing design language.
- Tests: one per matrix row (backend). One frontend test for the pill states.

## Tasks & Acceptance

**Execution:**
- [ ] state and power derivation, the off_since field and the missed-work report.
- [ ] host, notifier hold and release; skipped firings recorded.
- [ ] chat refusal while OFF.
- [ ] API and header switch.
- [ ] tests.

**Acceptance Criteria:**
- Given OFF, when an alarm is due and a report is ready, then nothing runs or sends. On ON, the alarm shows as skipped in the report and the held report is delivered once.
- Given two running jobs, when the owner turns off, then the header shows PAUSING (2), then OFF once both have parked, and no step is cut mid-way.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`: expected all pass
- `.venv\Scripts\python.exe -m ruff check src tests` and `-m mypy src`: expected clean
- `cd frontend && npx tsc --noEmit && npx vitest run`: expected clean
- 2026-12-05 review: full pytest green, ruff clean, mypy clean (324 files), frontend build OK (the builder reported 228 vitest tests passing). Live from the 21:34 restart. Live check: power ON → POST off (state off, alarms held) → "hi Dev" refused with no model call → POST on, with report "While I was off (since 21:35): 0 scheduled firings skipped, 0 jobs held, 0 failed."
- Open owner decisions (deferred-work):
  - (1) Held scheduler firings are caught up after ON, not dropped. Choose true skip-and-advance instead?
  - (2) Team job results and approval asks go through TeamNotify and are not held by the notifier. Jobs park while paused, so few slip through.
  - Held messages live in memory, so a restart while OFF loses them.

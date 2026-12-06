---
title: 'Jarvis: owner automations (scheduled team jobs with workspace, employee and instructions) and scheduled daily/weekly reports'
type: 'feature'
created: '2026-12-06'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\prd-v1-validation-2026-12-06.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The organisation PRD asks for:
- **§11.1–11.2:** automations the owner creates himself, each with ID, name, workspace, trigger, schedule, instructions, assigned employee, tools, permissions, last and next run, history and status, with create, edit, pause, resume, disable, run-now and view-errors controls;
- **§12.H:** an Automation page;
- **§10.3:** scheduled daily summaries and weekly reports.

Today a trigger (`domain/scheduling/trigger.py`) is only an alarm or briefing (a text). The weekly review runs only on request (`/api/reports/review`), and the marketing autopilot is hard-coded.

**Approach:** A new automation kind on top of the existing scheduler. No new thread: the existing scheduler tick fires it.
- **The automation** has name, workspace (project key), employee (member key), instructions (the job brief), schedule (daily / weekly days / monthly / once, at a time, in the owner's zone), enabled, and an optional `notify` (on finish / on failure only / never).
- **Firing:** the automation creates a normal team job for that employee in that workspace, with the instructions as the brief and the source `automation:<id>`. The usual permissions, approvals, routing, budgets and logging apply. Nothing bypasses them.
- **History:** each fire is recorded (fired at, job id, outcome when the job ends, error). Last run and next run come from it.
- **Controls:**
  - create, edit, pause/resume (enabled), delete (asks to confirm in the UI);
  - run now (fires immediately);
  - view history and errors.
- **API:** `/api/automations`, CRUD plus `/{id}/run` and `/{id}/history`.
- **UI:** a new "Automations" page in the side navigation, in the existing design: a list with status, next run, last outcome and actions; a form; and a history drawer.
- **Respects the ON/OFF switch:** it doesn't fire while OFF. Missed fires are recorded as "skipped (off)" and run once on ON only if `catch_up` is set (default off).
- **Built-in reports as seeded automations:**
  - "Daily summary": every day 21:00, the chief, no workspace. Instructions: summarise today: jobs done and failed, approvals waiting, spend, notable events, tomorrow's routine.
  - "Weekly report": Sunday 19:00, the chief. Instructions: run the weekly review.
  - Both are seeded once, disabled by default, so the owner turns them on.
- **Mona and the CEO** get a tool `automation.create` (L1) so the owner can say "every Monday 10 am ask Meera to plan the week's GHUMR posts". The tool validates the employee and workspace with `may_work_in`.

Owner decisions (2026-12-06): complete the PRD; light on resources.

## Boundaries & Constraints

**Always:**
- Storage: a table `automation` and a table `automation_run`, migration (next free number at build time, additive).
- Workspace isolation: an automation can only assign an employee to a workspace that employee may work in.
- At most one running job per automation at a time. A fire while the previous job is still open is recorded as "skipped (still running)".
- Every fire emits an event (`automation.fired`) linked to the job, so the activity log shows the lifecycle.

**Never:**
- No bypassing approvals or permissions. No new background thread. No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Create | Monday 10:00, Meera, ghumr, "plan the week's posts" | Saved; next run shown | Meera not allowed in the workspace: refused |
| Fire | due time | A team job for Meera in ghumr with that brief; run recorded | — |
| Run now | click | Fires immediately | — |
| Still running | due while the previous job is open | Recorded "skipped (still running)" | — |
| OFF | switch off at due time | "skipped (off)"; no job | catch_up: one run on ON |
| Failure | the job fails | Run outcome failed; notify per setting | — |
| Pause | toggle off | No fires until resumed | — |
| Daily summary | enabled, 21:00 | The chief's summary job; the reply reaches the owner | — |
| By voice or chat | "every Monday 10 am ask Meera…" | The automation.create tool makes it | Invalid: explains |

</frozen-after-approval>

## Code Map

- Domain: `domain/scheduling/automation.py` (the dataclass and next-run, reusing `Recurrence`). Repository and port; migration.
- `app/scheduling/automations.py`: the service (CRUD, fire, history). The fire is hooked into the scheduler tick (`app/scheduling/scheduler.py` / `entrypoints/service/host.py`). Jobs are created through the team (`team.delegate`-like internal call; find how jobs are created for the owner).
- The `automation.create` tool and its spec in a small module; the CEO and Mona get it.
- API: `entrypoints/api/automations_api.py`. Frontend: `pages/Automations.tsx` plus the nav entry and route.
- Seeds: the two report automations, disabled.
- Tests: every matrix row with a fake clock, fake team and repository; a frontend test for the page.

## Tasks & Acceptance

**Execution:**
- [ ] domain, migration, repository, service, scheduler hook, tool, API, page, seeds, tests.

**Acceptance Criteria:**
- Given an automation due now, then exactly one team job is created for the right employee and workspace, and its run appears in history.
- Given the Automations page, the owner can create, pause, run now and see history.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`, `ruff check src tests`, `mypy src`; `cd frontend && npx tsc --noEmit && npx vitest run`: expected clean

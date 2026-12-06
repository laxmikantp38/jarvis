---
title: 'Jarvis: employee on/off and reassignment, full status set, honest task statuses, and an enforced QA step for code work'
type: 'feature'
created: '2026-12-06'
status: 'in-progress'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\prd-v1-validation-2026-12-06.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** These organisation PRD gaps come from the 2026-12-06 validation:
- **§3.3:** the owner can't enable or disable an employee or reassign their jobs, and the status set lacks Reviewing, Paused and Error. This also covers AC-23: the office shows only idle, thinking, working, waiting and blocked.
- **§5.2 / §5.7:** jobs carry no verification result and no "awaiting external service" or "verified" status.
- **AC-12 / §7.2:** nothing forces an independent QA pass. The CEO is only told in his prompt to hand code to QA.

**Approach:**
1. **Employee enabled flag** (persisted, a table `member_state(member, enabled, reason, changed_at)`, migration at the next free number, additive).
   - A disabled employee takes no new jobs: delegation to them is refused with a clear reason, naming who else can do it, and the router won't send chat to them.
   - Their queued jobs stay queued (not lost) until re-enabled or reassigned.
   - API: `POST /api/team/{member}/enabled {enabled}`. UI: a switch on the employee card (Team page and office details panel).
2. **Reassign:** `POST /api/team/jobs/{id}/reassign {member}` moves a queued, paused or failed job to another employee who holds the needed tools and may work in that workspace. The job history records the move; running jobs are refused. UI: a "Reassign" action on the job controls.
3. **Statuses:** presence states gain `reviewing` (the QA member working on a handed-over job), `paused` (the employee disabled, or their job paused) and `error` (the last job of theirs failed in the last 10 minutes). The office and Team pages show them with distinct colours. The job board gains:
   - `verified` (a job that passed QA, or whose result was independently checked);
   - `awaiting external service` (a job waiting on a provider retry or a cooling model).
4. **Enforced QA for code work:** when a top-level job's actions include code changes (a successful `files.write` or `repo.*` write by the engineer) and the job finishes, the team automatically starts a QA child job for Ananya with the repo and changed files.
   - The parent's final report waits for QA.
   - QA pass makes the parent `verified`. QA fail sends the report with "QA failed: …" and marks the parent failed-QA, with a job note.
   - Setting `[team] enforce_qa_for_code = true`.
   - The QA job never re-triggers itself (QA's own actions are read-only).

## Boundaries & Constraints

**Always:**
- Use the existing job engine, presence and event paths. No new thread.
- Permission checks stay intact. Reassignment re-checks tools and workspace.
- Additive migration only.

**Never:**
- Never delete jobs. No auto-commit or push. No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Disable Zoya | switch off | New work to Zoya refused with a reason; queued jobs wait; office shows paused | — |
| Reassign | failed job → Meera | Moved; history note | Meera lacks the tools: refused |
| Code job | Dev writes files and finishes | QA job for Ananya starts automatically; parent waits | — |
| QA pass | Ananya passes | Parent verified; one report | — |
| QA fail | Ananya fails | Report "QA failed: …"; parent failed-QA | — |
| Error state | Dev's job failed 2 min ago | Office shows error for Dev | — |
| Awaiting external | the provider is cooling | Job shows awaiting external service | — |

</frozen-after-approval>

## Code Map

- `app/team/*` (use mixins; team.py is near the 500-line cap), `app/team/presence.py`, `domain/team/job.py` (statuses), `app/team/queue.py` (dispatch skip when disabled; reassign).
- API in a new module beside `team_api.py`. Frontend: the Team page, office details, job controls.
- Tests: each matrix row with fakes; a frontend test for the switch and the reassign action.

## Tasks & Acceptance

**Execution:**
- [ ] member_state, enable and disable, reassign, statuses, enforced QA, UI, tests.

**Acceptance Criteria:**
- Given a code-changing job by Dev, then a QA job runs automatically and the parent shows verified or QA-failed accordingly.
- Given Zoya disabled, then no new job reaches her and the office shows her as paused.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`, `ruff check src tests`, `mypy src`; `cd frontend && npx tsc --noEmit && npx vitest run`: expected clean

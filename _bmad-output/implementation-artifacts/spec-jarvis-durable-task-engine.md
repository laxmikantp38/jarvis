---
title: 'Assistant durable task engine: statuses, priority, deadlines, dependencies, retries, pause/resume/cancel, restart recovery'
type: 'feature'
created: '2026-11-28'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
baseline_tree: '17a4ded4e92119a9ed5b9e1dba931177caa7d507' # working-tree snapshot (repo had uncommitted work); diff against this
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\AUDIT-AND-PLAN.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The assistant's team jobs (repo `D:\projects\jarvis`; its display name is configuration only — never write it in source, docs or UI text) run on in-memory thread pools: no priority, deadline or dependencies, no pause/cancel/retry, and every open job is marked failed when the service restarts, so work is lost.

**Approach:** Make the team job the durable task: richer statuses and fields stored with the job, a DB-backed dispatcher that picks the next eligible job per employee (priority, then age, dependencies met, not paused), owner controls (pause, resume, cancel, retry), and restart recovery that re-queues instead of failing.

## Boundaries & Constraints

**Always:**
- Statuses: `created`, `assigned`, `planning`, `in_progress`, `waiting_input`, `waiting_approval`, `under_review`, `completed`, `failed`, `cancelled`, `paused`. Old stored values read as: queued→assigned, working→in_progress, waiting→waiting_approval, done→completed; no rewrite of old rows. `planning`, `waiting_input` and `under_review` exist in the model and UI but nothing sets them yet.
- New job fields: `project` (`ghumr`, `bazaar` or empty), `priority` (`low`, `normal`, `high`, `urgent`; default `normal`), `deadline` (optional datetime), `depends_on` (job ids), `expected_output` (text), `attempt` (1-based) and `retry_of` (job id), and the step log kept to the last 200 entries.
- Dispatcher: each employee runs up to its current worker count; the next job is the highest priority, then oldest, whose dependencies are all `completed` and which is not paused. If a dependency ends `failed` or `cancelled`, the dependent job becomes `failed` with "dependency <id> did not complete". Dependency cycles are refused at creation.
- Pause: a not-started job is held; a running job stops cooperatively between agent steps (the loop checks a stop signal) and is `paused`; resume puts it back in the queue and it restarts from its brief as the same job. Cancel: same stop path, status `cancelled`, children still open are cancelled too. Retry (only `failed` or `cancelled`): a new job with the same brief and fields, `attempt`+1, `retry_of` set; the original stays as it was.
- Restart recovery: `assigned` jobs are re-queued; `in_progress` and `waiting_approval` jobs become `failed` with "interrupted by a restart" and, when their attempt is below `team.auto_retry_attempts` (config, default 1), are retried automatically as a new linked attempt. Never re-run the same attempt.
- `team.delegate` accepts optional `project`, `priority`, `deadline` (ISO date/time in the configured zone), `depends_on` (comma-separated job ids) and `expected_output`.
- Controls: `POST /api/jobs/{id}/{pause|resume|cancel|retry}` (same-origin guard as `/ai`) and chat commands `pause <id>`, `resume <id>`, `cancel <id>`, `retry <id>`; the office operations cards show the new statuses, priority and buttons for those actions.
- Deadline passed on an open job: noted once in the job log and shown overdue; no automatic cancel.
- Schema: one additive Alembic migration `0012` adding indexed `priority` and `project` columns to `team_job` (fields also live in the job document). Back up `data/live/aos.db` first.
- Existing behaviour keeps working: delegation, `team.wait`, approvals park/resume, autopilot, Telegram replies, chat agents.
- Decision (owner, 2026-11-28): continuous run pre-approved.

**Never:**
- No Redis/queue service, no new runtime dependency, no git commits, no review/QA auto-chaining (later phase), no Kanban page (Phase 4).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Priority | engineer busy; queued normal A then urgent B | B starts before A | N/A |
| Dependency | C depends on A | C waits; starts when A completes | A fails → C failed "dependency A did not complete" |
| Cycle | D depends on E, E depends on D | refused at creation | message names the cycle |
| Pause running | job in_progress, pause | stops after the current step, status paused | N/A |
| Resume | paused job | re-queued, runs from its brief | N/A |
| Cancel | job with open children | job and open children cancelled | N/A |
| Retry | failed job | new job attempt 2, retry_of set | retry of a completed job refused |
| Restart | in_progress job attempt 1, auto_retry 1 | old failed "interrupted by a restart"; new attempt 2 queued | attempt already 2 → stays failed |

</frozen-after-approval>

## Code Map

- `src/aos/domain/team/job.py` -- `JobStatus` (queued/working/waiting/done/failed), `Job`, `Step`, `Board`; extend here (statuses, fields, transitions, alias read of old values).
- `src/aos/app/team/team.py` -- `assign` (~94), `talk` (~113), per-member `ThreadPoolExecutor` pools (~86), `_work`/`_resume`/`_settle`/`_fail`, `decided` (approval resume ~147), `_recover` (~338, today marks open jobs failed), `_refuse_cycles` (~326), `_current_job`. Replace pool submission with the dispatcher; keep the pools as the workers.
- `src/aos/app/agent/loop.py` -- `_drive` loop (~171-173): add a cooperative stop check between steps.
- `src/aos/app/team/tools.py`, `src/aos/app/execution/catalogue.py` (~361 `team.delegate`, optional inputs) -- new optional inputs.
- `src/aos/adapters/persistence/sqlite/studio_repository.py` -- `_job()` mapping, `SqliteJobRepository` (`save`, `get`, `recent`, `open`); `models.py` `TeamJobRow`; `migrations/versions/0011_model_usage.py` (style) -- migration 0012.
- `src/aos/app/intake/router.py` -- command table (~171), `_jobs` (~252): add pause/resume/cancel/retry.
- `src/aos/entrypoints/api/floor.py`, `floor_state.py` (`_jobs`), `static/floor.js` (`renderJobs` lanes) -- job JSON fields, action endpoints, cards; reuse `same_origin` from `ai_pages.py`.
- `src/aos/adapters/system/settings.py` -- `team.auto_retry_attempts`.

## Tasks & Acceptance

**Execution:**
- [x] domain job model + transitions -- statuses, fields, aliases.
- [x] migration 0012 + repository -- columns, mapping, queries for the dispatcher.
- [x] dispatcher in `team.py` + loop stop check -- priority, dependencies, pause/cancel/retry, recovery.
- [x] delegate inputs, intake commands, API endpoints, office cards -- controls.
- [x] tests -- every I/O matrix row with a fake agent and in-memory repository, plus a SQLite contract round-trip of the new fields and old-status aliases.

**Acceptance Criteria:**
- Given the live service restarted with an open job, then the job is recovered per the restart rule and the office shows it.
- Given a live `@ananya` job paused from the office and resumed, then it completes and its log shows both.
- Given existing old jobs in the live DB, then the office lists them with the new status names.

## Verification

**Commands:**
- `bash scripts/gate.sh` (in `D:\projects\jarvis`) -- expected: all green.
- Live: restart; create, pause, resume, cancel and retry a job via the API; restart mid-job and check recovery.

**Manual checks:**
- Office operations lanes at 1920x1080 show priority, status and action buttons.

## Implementation Notes

- Built by the builder agent; review patches by the same agent; migration 0012 applied live after backup (`data/backups-pre-0012/`); restarts and live checks in the main session.
- Live: pause (stopped after a step) → resume → continued; cancel → cancelled; retry → attempt 2 linked; restart mid-job → original "interrupted by a restart", attempt 2 completed; 42 old jobs read under new names. After patches: "cancel my 3pm meeting ..." reaches the chief; employee turns still answer.
- Found live: QA ran a never-ending `dev:test` dev server while asked only to list files; cancel cannot interrupt a running tool. The dev server was stopped by hand. Interrupting running tools is deferred.
- Gate green (~430 tests).

## Review Triage Log

Three layers; ~60 findings, grouped:
- high: multi-approval regression (decided dropped the parked agent) - patched; decided vs pause/cancel race - patched.
- medium: stop lost when a run parks; pause overwriting cancel; resume race; dependents failing while a retry runs; restart duplicating delegated work; wait returning on paused children; approvals left pending; chat resume losing the conversation; startup crash via notify under the lock; slot leak and unknown-member stall; chat commands hijacking sentences - all patched.
- low: cancel/pause not reported; grandchildren and late children; children not inheriting priority/project/deadline; duplicate job id; deadline parsing; overdue flag; retry() return and created_at; presence idle; downgrade; toast detail - patched.
- verification gaps: real Agent stop, Team.wait, Delegate fields, retries=0 and zone, intake commands, multi-approval and withdrawal, retry chains, restart lead-only - tests added.
- deferred: step-log write cost; /api/state job payload test; interrupting a running tool (found live).
- rejected: resume re-running the same job id (spec-defined; the executor's duplicate guard refuses identical non-idempotent calls); decided() past capacity (owner-initiated); past deadlines accepted.


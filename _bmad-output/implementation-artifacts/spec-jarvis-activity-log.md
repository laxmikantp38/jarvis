---
title: 'Jarvis: one activity log that connects command → task → employee → model → tool → QA → approval → outcome'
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

**Problem:** PRD §14 and J-21 ask for central activity logs that connect the whole lifecycle of a task: Owner Command → Task → Employee → Model → Tool Execution → Result → QA → Approval → Final Outcome. The log must be searchable and filterable by employee, workspace, module, task, provider and status. The pieces exist, but they are not connected:
- the event log (`event_log`: type, member, job_id, project, data) covers agent, task, approval, system, memory, alarm and meeting events;
- model calls sit in `model_usage` (with `job_id`);
- tool runs sit in the job's steps/actions.

What is missing:
- events for the owner's command, model calls and tool runs;
- a parent/child link between jobs, so a delegated job's activity hangs under its lead's;
- API filters beyond type;
- an Activity page. Today there is only a Settings > Audit list.

**Approach:** No new log store; build a read-side timeline over what is already recorded, plus a few new events.
- **New event types:** `command.received` (owner's message, its channel and workspace, text trimmed), `tool.ran` (tool, result ok/refused/failed, duration, short summary), `qa.result` (when the QA member finishes a job handed to her: pass or fail).
- **Model calls:** stay in `model_usage`; the timeline merges them by `job_id`.
- **Job links:** every event carries `job_id`. The job record already has `parent`, so the timeline builds the tree from that.
- **API:** `GET /api/activity` with filters (member, project, module, job, provider, status, text search, time range), paged. `GET /api/activity/job/{id}` returns the full lifecycle tree of a top-level job: its command, its events, its model calls, its tool runs and its child jobs nested, in time order.
- **Page:** an Activity page in the UI lists recent lifecycles (one row per top-level job, with the status, time, workspace, employees involved, models used and duration). It has filters and search, and a detail drawer showing the tree. Secrets are redacted with the existing redactor. It survives restarts because it is all in the database.

Owner decisions (2026-12-05): continuous run pre-approved; light on resources.

## Boundaries & Constraints

**Always:**
- **Light:** events are written where the action already happens: one `emit` per command and per tool run. The timeline is built on request with indexed queries (`event_log.job_id`, `model_usage.job_id`), not kept in memory. No new thread.
- **One extra column:** `event_log` gains a nullable, indexed `parent_job` column, migration `0027` (0026 is the feedback build's). It is set when an event's job has a parent, so a filter on a top-level job finds its children's events in one query. The migration only adds.
- **Module filter:** derived from the event type prefix (command, task, agent, tool, model, qa, approval, system, memory, alarm, meeting). Provider filter applies to model rows (`provider_id`). Status filter: ok, failed, refused, waiting.
- **Redaction:** tool summaries and command text go through `aos.common.logging_setup.redact` and are trimmed (`TEXT_LIMIT`). Never log a secret value.
- **Retention:** follow the event log's existing pruning. Do not add a new one.
- **UI:** a new route `/activity` in the side navigation, in the existing design (dark, deep blue, cards and tables as other pages). Filters across the top, lifecycle rows, and a drawer with a vertical timeline: Command → Job (employee, level) → model calls (model, latency, ok/failed/skipped, fallback) → tool runs → child jobs (indented) → QA → approval → outcome.

**Never:**
- Never change what other surfaces read from the event bus. The new types are additive, and existing subscribers ignore unknown types.
- No change to the job engine's behaviour. No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Owner command | Telegram "ask Dev to fix X" | `command.received` with channel and workspace; the job's events link to it | — |
| Tool runs | Dev runs repo.status, repo.diff | Two `tool.ran` events under the job, with result and duration | — |
| Delegation | CEO delegates to Dev, then Ananya checks | Tree: CEO job → Dev child → Ananya child with `qa.result` pass/fail | — |
| Model calls | 3 calls, 1 fallback | Shown in the job's timeline from model_usage, with the fallback marked | — |
| Approval | job waits on an approval | `approval.requested` / `approved` in the tree, with the outcome | — |
| Filter | provider=groq, status=failed | Only matching model rows and their lifecycles | — |
| Search | text "jhumki" | Lifecycles whose command or job title contains it | — |
| Secret in a tool output | output holds a key | Redacted in the summary | — |
| Restart | service restarted | All history is still there | — |

</frozen-after-approval>

## Code Map

- `src/aos/domain/events/entry.py` `TYPES`: add `command.received`, `tool.ran`, `qa.result`.
- `command.received`: the intake router entry (`src/aos/app/intake/router.py`, where the owner's text arrives and a job is started) emits it. Mind the 500-line cap: use a helper. The feedback builder may also be editing router.py, so keep the edit minimal and in a helper module.
- `tool.ran`: the executor (`src/aos/app/execution/executor.py` `_invoke`, or where an Action completes) emits it through the existing `announce` callback.
- `qa.result`: in the team, when a job of member `qa` finishes. Put it in a mixin or helper, not team.py (at the line cap).
- `migrations/versions/0027_event_parent_job.py`; `EventLogRow.parent_job`; the bus fills it when emitting (look up the job's parent through a small injected callable).
- New `src/aos/app/activity/timeline.py`: query and merge (events, model_usage, job steps) into lifecycle rows and a tree.
- New API `src/aos/entrypoints/api/activity_api.py`, registered like the others.
- Frontend:
  - new `frontend/src/pages/Activity.tsx`, plus components for the filters and the timeline drawer;
  - add the route and nav entry where the others are (find the router setup and side nav);
  - API client in `lib/api.ts`.
- Tests: one per matrix row (timeline builder with a temp DB; API; event emission). A frontend test for the page rendering a tree.

## Tasks & Acceptance

**Execution:**
- [ ] new event types and their emission (command, tool, QA).
- [ ] migration 0027 and parent_job filling.
- [ ] timeline module and API with filters.
- [ ] Activity page with filters and drawer.
- [ ] tests.
- [ ] Live: I (the orchestrator) back up, restart and check a real lifecycle. Do not touch `data/live`, run live evals or restart services yourself.

**Acceptance Criteria:**
- Given an owner command that leads to a delegated job and a QA check, when its lifecycle is opened, then the drawer shows command → CEO job → Dev job (models, tools) → Ananya QA result → outcome, in time order.
- Given filters provider=nvidia and status=failed, when applied, then only lifecycles with a failed NVIDIA call appear.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`: expected all pass
- `.venv\Scripts\python.exe -m ruff check src tests` and `-m mypy src`: expected clean
- `cd frontend && npx tsc --noEmit && npx vitest run`: expected clean
- 2026-12-05 review: full pytest green, ruff clean, mypy clean (344 files), frontend build OK. Live from the 22:25 restart; DB migrated to 0027 (backups pre-0026, pre-0027). Live APIs answer (/api/activity lists real lifecycles, /api/feedback/stats, /api/eval/runs).

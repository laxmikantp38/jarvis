---
title: 'New interface: Task Manager, Team Management, Notifications and Settings (design boards 4, 5, 12, 13)'
type: 'feature'
created: '2026-11-28'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
baseline_tree: 'd31d5ba3c99867def45c450d6dc65cec16829b68' # working-tree snapshot; diff against this
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\AUDIT-AND-PLAN.md'
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-ui-shell-command-center.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner wants every section of the new interface built to match the design boards (`D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\designs\03_Detailed_Page_Designs.png` pages 4 Team Management, 5 Task Manager, 12 Notifications, 13 Settings; also `01`/`02`) and only the new interface. These four sections still show "coming next", while old pages hold tasks, schedule, notifications, integrations, settings, memory and audit under `/legacy/...`. The assistant's display name is configuration only — never write it in source, docs, UI text or assets.

**Approach:** Build the four sections on real data with the boards' layout, reusing existing services and the durable task engine, then delete the old pages they replace.

## Boundaries & Constraints

**Always:**
- **Task Manager** (`/tasks`, board 5): tabs Kanban / List / Timeline / Workload. Kanban columns from the board: Backlog (created), To Do (assigned), In Progress (in_progress, planning), Under Review (under_review, waiting_approval, waiting_input), Completed, plus Failed/Cancelled/Paused shown in a collapsible lane; cards show title, workspace badge (colour per workspace), assigned employee avatar/initials, priority chip, deadline/overdue, progress from steps; card actions pause/resume/cancel/retry via the existing guarded `/api/jobs/{id}/{verb}`; "New task" form (title/brief, employee, workspace, priority, deadline, depends on, expected output) creating a job through a new guarded endpoint; task detail drawer with log, dependencies, attempts, approvals. The owner's personal to-do list (owner tasks, the old `/legacy/tasks`) is a "My tasks" tab in the same section (add, done, drop). Follows the workspace selector.
- **Team Management** (`/team`, board 4): one card per employee (photo if cast, else initials; name, role, workspaces, status, current task, tasks done/failed, success rate, tokens/cost today); detail page per employee (`/team/:key`): skills/tools, model list (link to AI Control Center), task history, execution log, pause/resume all of that employee's open work, "Assign task".
- **Notifications** (`/notifications`, board 12): live feed from the event stream + stored events, filter chips (All, Tasks, Approvals, Development, Marketing, Videos, System), per-workspace labels, mark-read stored per browser; shows notification policy (quiet hours, daily budget) read from settings.
- **Settings** (`/settings`, board 13): General (assistant name read-only from `AOS_AGENT_NAME` with how to change, owner name, timezone), Integrations (Telegram connected yes/no, social accounts per workspace with connected state, provider keys → link to AI Control Center), Notifications policy, Security & access (loopback-only notice, roots, trusted shell state), AI & models (link), Appearance (theme stays dark), System (environment, version, uptime, backups list, start-at-login state), Memory (user facts, the old `/legacy/memory`), Audit (actions, the old `/legacy/audit`). Read-only where the setting lives in config, with the exact config key shown; editable only where an API already exists.
- Reuse the boards' components already in `frontend/` (glass cards, chips, avatars, progress bars); visual match the boards (spacing, card sizes, column headers, coloured status chips); responsive; real data only; empty states plain.
- After verification delete the replaced old pages and handlers: `/legacy/tasks`, `/legacy/schedule` (keep its data API for the Alarms section later), `/legacy/notifications`, `/legacy/integrations`, `/legacy/settings`, `/legacy/memory`, `/legacy/audit`.
- Another builder is adding other sections in parallel: before editing `frontend/src/app/App.tsx`, `sections.ts` or `Shell.tsx`, re-read the file and change only your own entries.
- Decision (owner, 2026-11-28): continuous run pre-approved; only the new interface; match the design.

**Never:**
- No fabricated numbers, no hard-coded product name, no git commits, no change to job rules.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| New task | form: Ananya, railzy, high, deadline tomorrow | job created, appears in To Do live | outside her workspaces → inline error |
| Card control | pause an in-progress card | moves to Paused lane live | API error → toast |
| Filter | selector = GHUMR | only GHUMR jobs on the board | N/A |
| Employee | open /team/qa | Ananya's history and stats | N/A |
| Notification filter | chip Approvals | only approval events | N/A |
| Settings | Telegram not configured | "not connected" + config key shown | N/A |

</frozen-after-approval>

## Code Map

- Backend: `src/aos/entrypoints/api/floor.py` (`/api/jobs/{id}/{verb}`, `/api/talk`), `floor_state.py`, `app.py` (legacy pages), `money_pages.py`/`plan_pages.py` untouched here; owner tasks: `runtime.tasks` (work repository); events: `/api/events`; settings: `adapters/system/settings.py`; backups: `paths.backup_dir`.
- Frontend: `frontend/src/pages/`, `components/`, `lib/api.ts`, `App.tsx`, `sections.ts`.

## Tasks & Acceptance

**Execution:**
- [x] APIs: create job, owner tasks CRUD, team stats, settings summary (read-only), notification feed.
- [x] Pages: Task Manager (5 tabs), Team + employee detail, Notifications, Settings.
- [x] Delete replaced old pages.
- [x] tests: pytest per API and matrix row; Vitest for kanban grouping, filter, new-task form errors, notification chips.

**Acceptance Criteria:**
- Given the live service at 1920x1080, then the four sections match the boards' layout with live data and the old pages are gone.

## Verification

**Commands:**
- `bash scripts/gate.sh`; `cd frontend && npm run build && npm test` -- all green.

## Implementation Notes

- Built `tasks_api.py`, `team_api.py`, `notifications_api.py` and `settings_api.py`, plus restored features:
  - `command_api.py`: `POST /api/command` goes through intake on channel `local-ui`. The command bar uses it for text and voice.
  - `today_api.py`: `GET /api/today`, shown as the "Today's plan" card.
  - Settings lists the channels.
- Owner tasks can now be edited and deleted. The task repository gained `remove()`.
- Verified live 2026-11-28:
  - "Create an Instagram campaign" gets the reply "Which workspace - GHUMR, GHUMR Bazaar or Railzy?".
  - `status` answers.
  - The Today card renders.
  - Gate is green.

## Review Triage Log

- Patched:
  - The lost Ask path, the Today/ranking view and the channels list.
  - Loopback text now follows `server.host`.
  - New Alarms category.
  - Team: `_today` computed once, and a missing presence row no longer causes a 500.
  - JobCard keyboard; Drawer modal behaviour and focus.
  - Deadline sent with the zone offset.
  - Timeline clamp.
  - Mark-all-read per scope.
  - Pause-all confirmation.
  - Key collisions.
- Deferred: none.

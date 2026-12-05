---
title: 'New interface: Reports & Analytics, Alarms & Scheduler, Development Center, Content Studio (design boards 6, 8, 9, 11)'
type: 'feature'
created: '2026-11-28'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
baseline_tree: 'd31d5ba3c99867def45c450d6dc65cec16829b68' # working-tree snapshot; other builders were running in parallel
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\AUDIT-AND-PLAN.md'
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-ui-shell-command-center.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Four sections still say "coming next": Reports & Analytics, Alarms & Scheduler, Development Center and Content Studio (design boards `D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\designs\03_Detailed_Page_Designs.png` pages 6, 8, 9, 11). The original features that belong there live only in old pages or have no UI: goals, revenue/expenses, decisions, experiments, weekly review (`/legacy/goals`, `/legacy/revenue`, `/legacy/decisions`, `/legacy/experiments`, `/legacy/review`), routine triggers and the alarm escalation, repository status, and the UGC video studio. The owner wants all of them in the new interface, matching the design. The assistant's display name is configuration only — never write it in source, docs, UI text or assets.

**Approach:** Build the four sections on real data with the boards' layout, reusing existing services, add a persistent alarm model so alarms can be created and edited, then delete the old pages they replace.

## Boundaries & Constraints

**Always:**
- **Reports & Analytics** (`/reports`, board 9): KPI tiles (tasks completed, QA pass rate from QA job outcomes, videos made, model calls/tokens/cost) for a chosen range (7/30/90 days) and the workspace selector; charts (task completion trend, tasks by workspace donut, top performers by employee) built from real job/usage data with inline SVG (no chart library); sections for Goals (tree + pace), Money (revenue/expenses ledger with add forms), Decisions, Experiments, Weekly review — the old features, real data, editable where an API exists or is added.
- **Alarms & Scheduler** (`/alarms`, board 11): list of alarms/schedules with title, schedule (one-time date+time, daily, weekdays, weekly day, monthly day), channel (Telegram, in-app, desktop beep), enabled toggle, next run, last run, acknowledgement; create/edit/delete form; snooze 10/30 min and acknowledge; timezone from settings (Asia/Kolkata). Persist in the existing `trigger` table extended by an additive migration (one-time date, monthly day, kind alarm/briefing, snooze_until, acknowledged_at); the scheduler fires them (existing tick), escalation for critical ones as today; the seeded routine (wake/gym/stand-up) shows here as editable alarms. Missed alarms after downtime follow the existing catch-up rule. API guarded like the others.
- **Development Center** (`/dev`, board 8): per configured repository (ghumr, bazaar, railzy, naxova, assistant): branch, uncommitted changes count, last commits (git log via the existing repo tools' runner, read-only), scripts available, last QA/test runs (from jobs), open developer/QA jobs; buttons that create developer/QA jobs ("Run tests", "Investigate an issue") through the task API; never pushes, deploys or commits from the UI.
- **Content Studio** (`/content`, board 6): Create video wizard for business workspaces (product picker from the real catalogue, concept/script/scenes editor, voiceover text, format 9:16 → job for the Business Social Media Manager via `marketing.make_video`), My videos (assets of kind video with player, status, approve/reject/publish through the guard), Assets (images), Templates (brand kits read-only). Personal vlog material stays in Personal Creator Studio, not here.
- Reuse the boards' components in `frontend/`; match spacing/cards/headers of the boards; responsive; real data; empty states plain.
- After verification delete the replaced old pages and handlers: `/legacy/goals`, `/legacy/revenue`, `/legacy/decisions`, `/legacy/experiments`, `/legacy/review`, `/legacy/schedule`, `/legacy/marketing` (if not already deleted), plus `/legacy/ask`; keep data APIs.
- Before editing `frontend/src/app/App.tsx`, `sections.ts` or `Shell.tsx`, re-read the file and change only your own entries (other builders may have changed them).
- Schema: one additive Alembic migration for the alarm fields; back up `data/live/aos.db` first.
- Decision (owner, 2026-11-28): continuous run pre-approved; only the new interface; match the design.

**Never:**
- No chart library, no fabricated data, no push/deploy/commit from the UI, no hard-coded product name, no git commits.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| One-time alarm | "Review GHUMR campaign" tomorrow 11:00 Telegram | listed with next run; fires once at 11:00 IST | past time → inline error |
| Monthly | day 1 at 09:00 | next run on the 1st | day 31 in a 30-day month → last day |
| Snooze | fired alarm, snooze 10 min | fires again 10 min later | N/A |
| Restart | service restarts before an alarm | still fires on time | N/A |
| Reports range | 7 days, GHUMR | KPIs/charts only from GHUMR jobs in range | no data → empty state |
| Dev | repo railzy | branch, changes, last commits shown | repo missing → error card |
| Video | wizard submitted | manager job created with make_video brief | out-of-workspace → error |

</frozen-after-approval>

## Code Map

- Alarms: `src/aos/domain/scheduling/` (trigger, recurrence), `app/scheduling/scheduler.py`, `waking.py`, `trigger_repository.py`, routine seed `app/scheduling/routine.py`.
- Reports: `app/finance/`, `domain/goals/`, `judgement_repository.py`, `money_pages.py`, `judgement_pages.py`, usage service, job repository.
- Dev: `adapters/execution/repo_tools.py` (git helpers), `settings.access.repos`.
- Studio: `app/marketing/studio.py`, `adapters/web/store_catalogue.py`, `marketing/tools.py`.
- Frontend: `frontend/src/pages/`, `App.tsx`, `sections.ts`.

## Tasks & Acceptance

**Execution:**
- [x] alarm model + migration + API + scheduler support.
- [x] reports, dev and studio APIs.
- [x] four pages; delete replaced old pages.
- [x] tests: every matrix row (pytest) + Vitest for the alarm form, report filters and the wizard.

**Acceptance Criteria:**
- Given the live service at 1920x1080, then the four sections match the boards with live data, an alarm created for two minutes ahead fires on Telegram/in-app at the right IST time, and the old pages are gone.

## Verification

**Commands:**
- `bash scripts/gate.sh`; `cd frontend && npm run build && npm test` -- all green.

## Implementation Notes

- Built `alarms_api.py` and `app/scheduling/alarms.py` (migration 0016), `reports_api.py` with the ledger and judgement APIs, `dev_api.py` and `studio_api.py`, plus the four pages. The old goals, revenue, decisions, experiments, review, schedule and ask pages are deleted.
- Alarms:
  - Silencing is per alarm (`Waking.silence(key)`).
  - Snooze and acknowledge work only while the alarm is ringing.
  - The scheduler lock is shared with edits.
  - Critical alarms escalate on any channel.
- Verified live 2026-11-28:
  - A one-time in-app alarm for 21:31 IST fired at 21:31 and showed as ringing.
  - Snooze 10 moved it to 21:43.
  - Acknowledge on the snoozed alarm was refused.
  - The test alarm was deleted.
  - All four APIs return 200, and the gate is green.

## Review Triage Log

- Patched (alarms): the whole alarms list (silence scope, beep ownership, critical on any channel, snooze cleared on toggle and delete, acknowledged state kept on edit, past-time check only on schedule change, lock, boolean parsing, offset times refused, beep fallback, unknown kind/channel).
- Patched (reports): probability range, GET that wrote, finished_at window, QA label, judgement days, alternatives, ledger edit and delete, donut rounding.
- Patched (dev): word-boundary matching, unborn HEAD, porcelain -z.
- Patched (studio): brand filter, no studio, host compare, seconds, wizard state, 90-second cap.
- Deferred: "QA pass rate" from real test verdicts once QA jobs record verdicts.

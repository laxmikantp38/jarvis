# How Jarvis measures up against the organisation PRD (v1.0)

Written 2026-12-06 overnight, for the owner. This is a read-only check of the code as it stands, before the overnight fixes.

## Summary

- **19 of 25 acceptance criteria are met.** AC-12 (independent QA) and AC-23 (office states) are partly met. AC-18 (scheduled automations) is met only for alarms and briefings.
- **Biggest gaps:**
  1. Budgets and cost limits (§19.2).
  2. Automations that the owner creates himself, with an Automation page (§11).
  3. A QA and JARVIS review step that is enforced, not just asked for (§7.2, AC-12).
  4. The documentation set (§25).
  5. Task fields and statuses (§5.2, §5.7).
  6. Switching employees on or off and reassigning their work, plus the full status list (§3.3).
  7. Model limits and priorities (§4.2–4.3).
  8. Scheduled daily and weekly reports (§10.3).
  9. Standing permission grants (§14).
  10. Retry limits and a list of permanently failed jobs (§5.6).
  11. Editing knowledge entries, with history (§15.3).
  12. A restore command for backups (§16.1).

## Acceptance criteria

| AC | Status | Note |
|---|---|---|
| 01–11 | Met | App start, records kept, employees, roles and permissions, providers, models, routing, failover, restart survival, no duplicate runs, delegation |
| 12 Independent QA | Partly met | Ananya is a separate employee, but no rule forces her review before a job counts as done |
| 13–17 | Met | Separate workspaces, business and personal social kept apart, real product assets and branding, approval for publishing, Telegram |
| 18 Scheduled automations | Met for alarms and briefings only | Owner-created automations are missing (see §11 below) |
| 19–22 | Met | Pause and resume, audit trail, usage and cost, dashboard shows real activity |
| 23 Office shows real states | Partly met | No Reviewing, Paused or Error states yet |
| 24–25 | Met | Delegation can't bypass permissions; regression tests exist |

## Key requirements beyond the acceptance criteria

| Requirement | Status | Gap |
|---|---|---|
| §3.3 Employee management | Partly met | No department field; incomplete status list; no switching an employee on or off; no reassigning their work |
| §4.2–4.3 Model registry | Partly met | No usage limits, provider priority or rate limits; no error history per model |
| §5.2 Task fields | Partly met | No required capabilities, selected model or verification result. Priority names differ from the PRD |
| §5.4–5.5 Parallel tasks and dependencies | Met | |
| §5.6 Queue | Partly met | No general retry limit; no list of permanently failed jobs |
| §5.7 Honest task statuses | Partly met | No "awaiting external service" or "verified" status |
| §7.2 Publishing workflow | Partly met | No required JARVIS and QA review before the owner's approval |
| §8.4 Creative asset store | Partly met | No version history |
| §10.1 Telegram commands | Met | |
| §10.3 Scheduled summaries | Partly met | The weekly review runs only when asked; nothing scheduled daily or weekly |
| §11.1–11.2 Owner automations | Missing | Triggers are only alarms and briefings |
| §11.3 Startup checks | Met | Small gap: providers aren't actively tested at startup |
| §12 Dashboard | Partly met | No Automation page |
| §14 Permission grants | Partly met | No recorded standing grants for defined workflows |
| §15.3 Knowledge screen | Partly met | Entries can't be edited; no history of changes |
| §16.1 Backups | Met | Small gap: there's a restore drill but no restore command |
| §19.2 Budgets | Missing | No money limits, budget alerts or "free models only" switch |
| §25 Documentation | Missing | None of the 10 required documents exist yet |

## Items that may not be needed under this PRD

These are listed only. Nothing will be removed without your OK (PRD rule 3).

1. Dead "coming next" page code: `frontend/src/app/App.tsx` `ComingNext`/`BUILT`.
2. Server endpoints that only the tests use:
   - `/api/approve/{id}` and `/api/deny/{id}`, which duplicate `/api/approvals/{id}/{verb}`;
   - `/api/state`, `/api/models` and `/api/reload`.
3. Two separate task systems: your own to-dos (`/api/owner-tasks`) alongside the team's jobs.
4. `Level.may_be_granted_in_advance`, which nothing uses.
5. Features outside this PRD:
   - the commute briefing and the "modes";
   - in Reports: finance, goals, decisions and experiments.
6. Stray files at the repo root:
   - a 52 KB file named `after`;
   - two recordings, `varanasi-voice-1.wav` and `varanasi-voice-2.wav`;
   - `docs/N-a.pdf`.

## Overnight plan

I'll build these in order, each one reviewed and tested before the next starts:
- budgets;
- automations and the Automation page;
- scheduled daily and weekly reports;
- an enforced QA review;
- employee status, on/off switching and reassignment;
- task fields and statuses;
- the documentation set.

Your own requests are built alongside: "Jarvis, call me", approvals sent from Jarvis's Telegram account, and the helmet and voice animation.

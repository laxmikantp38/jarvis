---
title: 'Telegram: slash commands, Request-changes button, workspace labels, rate limit (Phase 3)'
type: 'feature'
created: '2026-11-28'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
baseline_tree: '763b1b7d814a841c5aa7cce0fdfd2b6ef362646d'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\AUDIT-AND-PLAN.md'
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\ADDENDUM-WORKSPACES-IMPACT.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner runs the company from Telegram, but slash commands are dropped. Approvals offer only Approve and Deny, with no "Request changes". Notifications do not always say which workspace they are about. A burst of events can flood the chat. The PRD (Phase 3) and the addendum (§7: "Telegram notifications and voice responses must clearly identify the workspace") require these. The assistant's display name is configuration only. Never write it in source, docs, UI text or assets.

**Approach:** Extend the existing Telegram channel and intake; do not rebuild them.

## Boundaries & Constraints

**Always:**
- **Slash commands** (`telegram_channel.py` must stop dropping them):
  - `/start`, `/help`
  - `/status`, `/projects`, `/team`, `/tasks`, `/approvals`, `/reports`, `/videos`, `/alarms`
  - `/ghumr`, `/bazaar`, `/railzy`, `/etu`: the summary for that workspace
  - `/pause`, `/resume`, `/stop`: pause, resume and emergency stop through the existing intake and job-engine commands
- Each command maps to an existing intake command or a read service. Replies are short plain text in the bot's existing style. `/help` lists the commands.
- Register the command menu with Telegram (`set_my_commands`) on start; a failure is logged, never fatal.
- **Approvals:** buttons become Approve, Reject and Request changes. "Request changes" asks the owner for one line of feedback (a 10-minute pending reply, the same mechanism as the "Which workspace?" follow-up). That feedback goes back to the job as owner input, and the job returns to the employee with the feedback. Approve and Reject keep today's behaviour.
- **Workspace labels:** every outbound notification about a job, asset, approval or alarm tied to a workspace starts with the workspace name, for example "GHUMR: New campaign completed." or "Railzy: Website health warning." Put this in one place in the notifier and policy path, not in each caller. Messages with no workspace stay as they are.
- **Rate limit:** at most N messages per minute to the chat (config `[telegram] max_per_minute`, default 20). Extra messages are combined into one digest when the window ends. Critical alarms and approvals bypass the limit.
- **Safety and scope:**
  - The owner chat-id filter stays. Nothing from other chats is handled.
  - No real social publishing.
  - Tests use fakes, never the real bot token.
- Decision (owner, 2026-11-28): continuous run pre-approved.

**Never:**
- No new bot or second token. No webhook (long polling stays). No hard-coded product name. No git commits. No live messages sent during tests.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Help | `/help` | the list of commands | N/A |
| Workspace | `/railzy` | Railzy summary: open, in progress and done jobs, site health | unknown workspace → help line |
| Stop | `/stop` | the existing emergency stop runs; reply confirms | N/A |
| Request changes | button, then "make it shorter" | the job gets the feedback and goes back to its employee | no reply in 10 min → expires quietly |
| Label | Bazaar job fails | "GHUMR Bazaar: … failed" | N/A |
| Flood | 50 events in 1 min | 20 messages + 1 digest | critical and approvals still arrive at once |
| Other chat | message from another chat id | ignored | N/A |

</frozen-after-approval>

## Code Map

- `src/aos/adapters/channel/telegram_channel.py` (`_on_update`, `_on_button`, `_buttons`)
- `src/aos/app/intake/` (router, `execution_commands.py`)
- notification policy and notifier: `adapters/notification/`, `app/notifications`
- approvals: `domain/execution/approval.py`
- job engine (owner input / waiting_input)
- `settings.py` (`[telegram]`)

## Tasks & Acceptance

**Execution:**
- [ ] slash commands + menu
- [ ] Request changes
- [ ] workspace label
- [ ] rate limit + digest
- [ ] tests for every matrix row (fakes)

**Acceptance Criteria:**
- Given the live service, then `/help`, `/status` and `/railzy` answer in the owner's chat. An approval shows three buttons. A workspace job's notification starts with its workspace name.

## Verification

**Commands:**
- `bash scripts/gate.sh` -- all green.

- 2026-12-05: closed on the owner's "flush all pending". Code audit: built and tested (pytest 1192, tsc, vitest 223 green). Remaining live/visual checks moved to deferred-work.md.

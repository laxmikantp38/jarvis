# Permissions

Everything a team member does outside its own reasoning is a tool call, and every tool call goes through
the executor (`src/aos/app/execution/executor.py`). The executor checks the member holds the tool, applies
the tool's permission level, asks for approval when needed, refuses duplicates, and writes the result
(or the refusal) to the append-only `action_record` log.

## Levels

Defined in `src/aos/domain/execution/permission.py`. Levels are ordered, so "at least L2" is a comparison.

| Level | Name | Meaning | Approval | Approval expires |
|---|---|---|---|---|
| L0 | Observe | Read, analyse, summarise. Changes nothing. | No | — |
| L1 | Safe | Creates something local and reversible: a draft, a task, a file in an allowed folder. | No | — |
| L2 | Approval | Outward-facing or affects production. | Every time | 30 minutes |
| L3 | High risk | Destructive or irreversible. Never batched, never in advance. | Every time, **local interface only** | 5 minutes |

A tool registered without a level gets **L2**, never L0 or L1. Lowering a tool's level produces an explicit
warning ("could then run unattended") and the change is recorded in the audit log.

Examples from the catalogue (`app/execution/catalogue.py`, `desktop_specs.py`, `routine_specs.py`):

| Level | Tools |
|---|---|
| L0 | `files.read`, `files.list`, `web.fetch`, `memory.recall`, `repo.status`, `repo.read`, `repo.search`, `repo.diff`, `site.audit`, `site.compare`, `marketing.products`, `marketing.product`, `marketing.insights`, `marketing.describe_*`, `system.info`, `system.processes`, `team.status`, `team.wait`, `desktop.apps`, `desktop.open`, `desktop.window`, `desktop.read`, `routine.list`, `routine.next`, `routine.snooze`, `telegram.call_owner` |
| L1 | `files.write`, `memory.remember`, `task.create`, `team.delegate`, `team.important`, `automation.create`, `repo.run`, `repo.branch_and_commit`, `marketing.make_image`, `marketing.make_video`, `marketing.caption`, `marketing.plan_save`, `system.open`, `system.notify`, `system.screenshot`, `system.clipboard`, `desktop.type`, `desktop.click` (see per-call levels), `routine.add`, `routine.change` |
| L2 | `repo.push`, `repo.pull_request`, `repo.issue`, `routine.remove`, `marketing.publish` (while `[marketing] auto_publish = false`, the default), `shell.run`, `system.powershell`, `system.kill`, `system.power` (while `[access] trusted_shell = false`, the default) |
| L3 | `files.delete`, `deploy.production` |

Two settings in `config.toml` lower specific tools, and both are off by default:

- `[access] trusted_shell = true` makes `shell.run`, `system.powershell`, `system.kill` and `system.power`
  L1 (unattended).
- `[marketing] auto_publish = true` makes `marketing.publish` L1. The exact-post approval below then does
  not apply.

## Approvals

An approval (`src/aos/domain/execution/approval.py`, table `approval_request`) authorises **one** action and
then expires. It is not a setting, a session or a standing rule.

- **Asking.** The job parks in `waiting_approval`. The card shows the action in one line, its target and
  what cannot be undone. It appears on the Approvals page and in the chat, and on Telegram: from the
  assistant's own account (reply `yes <id>`, `no <id>` or `changes <id>: ...`) or, as a fallback, from the
  bot with Approve / Decline / Request changes buttons.
- **States:** pending → granted, refused or expired → used. A granted approval is spent by exactly one run.
- **Channels.** L2 can be approved from the local interface, the CLI or Telegram. L3 only from the local
  interface or CLI: a hijacked chat session must not be able to authorise destruction.
- **Fingerprint.** Each request carries a fingerprint: a hash of the tool name and its inputs (key order does
  not matter). When an approved call runs, the executor recomputes it; any difference is refused with "the
  approved request was for different inputs; ask again". Completed fingerprints are remembered, so the same
  concrete action is never run twice, even across a restart.
- **Interface guard.** Approve and deny endpoints (`POST /api/approvals/{id}/{verb}`) refuse requests that do
  not come from the interface's own origin.

### Exact-post approval for publishing

For `marketing.publish` the approval covers the exact post, not just the asset id. When it asks, it records
a snapshot: the asset id, a SHA-256 of the media file, caption, title, hashtags parsed from the caption,
platforms, the destination account ids and the scheduled time (empty means now). The snapshot is shown on
the card (platform, account, the first 300 characters of the caption, hashtags, time, media name) and its
digest is part of the fingerprint.

At publish time the snapshot is rebuilt and compared. Any difference refuses the publish and names the field
("the caption changed after approval"); the refusal is logged as `approval.refused_changed`. Editing a
caption after approval is allowed, but the old approval then fails and a new one is needed: at most one new
request per publish attempt, never a loop. There are no blanket or campaign approvals. Approvals stored
before this rule existed are refused ("the approval was given without the post's details").

Publishing is further limited by the publish guard (see [workspaces.md](workspaces.md)). No social account is
connected today, so nothing can be published yet.

### Standing grants

Not built. Every L2 and L3 action is approved individually.

## Per-call levels for desktop control

A tool can raise its level for a particular call (`ToolSpec.raises` and `level_for(inputs)`), and the
executor and agent loop always use the per-call level:

- `desktop.click` is L1, but a click whose control name contains *send, pay, buy, purchase, delete,
  remove, submit, confirm* or *place order* is **L2** and needs approval
  (`app/execution/desktop_match.py`).
- `desktop.type` is L1 and reads the text back afterwards. Click and read need the optional `pywinauto`
  package; until it is installed, `desktop.type` reports `unverified` and click/read fail with the pip
  command to run.
- The desktop tools never act on the assistant's own window or process.
- Force-ending a program stays with `system.kill` (L2).

## Workspace isolation

Enforced in code, not only in prompts. Summary (details in [workspaces.md](workspaces.md)):

- A member works only in its own workspaces (`Member.may_work_in`); assigning or dequeuing a job elsewhere
  is refused with the reason.
- File tools check the member's division: personal work cannot read business repositories or marketing
  data; business work cannot read the personal folders. The Chief of Staff is not restricted. Refusals are logged.
- Memory is scoped by workspace; business members cannot read personal-workspace memory.
- A post can only go to an account owned by the job's workspace, of the publishing member's division, and
  connected. Everything else is refused and logged.

## The local interface

- The service binds to `127.0.0.1` only (`[server] host`), so it is not reachable from other machines.
- Every changing request (`POST`, `DELETE`) is refused unless its Host and Origin are the service itself.
  This stops another website (cross-site requests, DNS rebinding) from driving the API.

## ON/OFF switch

The header switch (`GET|POST /api/system/power`, `app/system/`) has three states:

- **ON:** normal.
- **PAUSING:** the switch was turned off and running jobs are finishing their current model or tool step.
  No new autonomous work starts. It becomes OFF by itself when nothing is running.
- **OFF:** no scheduled firings, alarms, automations, marketing autopilot, queue dispatch, escalation or
  new AI requests from autonomous work. Autonomous notifications are held, not dropped. Direct chat gets
  "I'm switched off; turn me on from the header." without a model call. The dashboard and manual pages keep
  working. The voice still hears its wake word and speaks the refusal.

Turning ON resumes the queue, releases held notifications (oldest first, the newest 20 with "and N more")
and reports what happened while off: scheduled firings skipped, jobs held and failures. The state is kept in
`data/<env>/state/system.json`, so it survives a restart.

Related controls: `/pause`, `/resume` and `/stop` on Telegram (`/stop` is the emergency stop: pause and
cancel every open job; the API version needs `{"confirm": true}`), and Settings → System.

Known gaps (owner decisions pending, see [known-issues.md](known-issues.md)): held scheduler firings are
caught up after ON rather than skipped; team job results and approval asks are not held by the notifier;
held messages are in memory only, so a restart while OFF loses them.

## Escalation

Important things that wait on the owner are chased (`app/notification/escalation.py`, `escalator.py`, table
`escalation`, settings `[escalation]`):

- **What escalates:** every pending approval at L2 or above, and jobs flagged important (by a member with
  `team.important`, or by the owner with `POST /api/escalations/job/<id>`, optionally `{"critical": true}`;
  `DELETE` dismisses, `GET /api/escalations` lists). A flagged job starts escalating when it finishes
  (completed or failed); a cancelled job stops it.
- **Steps**, with `reminder_gap_min` (5) after a reminder and `call_gap_min` (5) after a call:
  1. the approval card or job report itself (reminder 1);
  2. a text reminder;
  3. a voice-note reminder;
  4. then a Telegram call, up to `calls` times (3, never more). A call that cannot be placed becomes a voice
     note and still counts.
- **Stops when** the owner acts (approve, decline, request changes), the approval expires or is withdrawn,
  he replies to a reminder quoting the item's id, or he answers a call (every item on that call stops and
  one "still waiting" text follows). After the last call it stops as exhausted.
- **Shared:** one reminder lists every item that is due; one call covers every item in its call phase
  (up to 3 read out, the rest counted) and never comes within `call_gap_min` of the previous call.
- **Quiet hours, modes and OFF:** only items marked critical remind or ring; the rest wait, without
  advancing, until the block ends. While OFF the escalation is paused and carries on from its step on ON.
- **Call limits** (`[telegram_caller]`): 6 an hour and 30 a day, to the configured `call_target` only.
- There is no interface button to flag a job yet; use the API or ask a member.

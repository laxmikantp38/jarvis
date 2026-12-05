---
title: 'Persistent conversation: history survives restarts, every message carries the earlier context'
type: 'bugfix'
created: '2026-11-29'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner (2026-11-29): "The conversation should already be there with the previous chat, so it has the old context as well. Currently every time it takes a new context." There are three causes:
- `presence._talk` (the lines shown in the panel) and `Team._chats` (the agents holding the thread) live only in memory, so a restart wipes them.
- The command bar now sends text through `/api/command` → `intake.handle`. Free text there becomes a fresh job via assign, not `team.talk`, so it never gets the conversation thread.
- Threads are keyed by `member:project:ro|rw`, so switching the workspace selector starts a new conversation.

The assistant's display name is configuration only; never write it in source.

**Approach:** Persist conversation messages. Feed the recent conversation into every assistant run that comes from the owner's conversation, whatever the channel. Show the stored history in the panel.

## Boundaries & Constraints

**Always:**
- **Storage:** a new table `conversation_message` (id, member, speaker `owner`/`assistant`, text, created_at, channel `local-ui`/`telegram`/`voice`, project, job_id nullable), added by one additive Alembic migration. Every owner message and every assistant reply from the conversation is stored: the UI command bar (typed or spoken), Telegram text and voice notes (as the transcript), and the chat endpoint.
  - **Existing data:** none to migrate. The in-memory lines start empty.
- **One continuous thread per member:** for the chief, one thread across channels and across workspaces. A workspace switch adds a small system note such as "Workspace: Railzy", stored as an assistant-side note, but does not start a new thread. `@member` threads stay per member.
- **Context into every run:** when a job starts from the conversation (talk, `/api/command` free text, or Telegram free text), the agent's prompt gets the recent thread.
  - **What is included:** the last N messages (default 30, config `[conversation] context_messages`), within a token budget (default 6,000 tokens, `[conversation] context_tokens`), oldest dropped first. In-memory agents are reused where they still exist, but correctness must not depend on them: after a restart, the thread is rebuilt from the database.
  - **Rolling summary:** when older messages are dropped, prefix a stored rolling summary, refreshed every 20 messages with the cheap model through the existing model ladder. If the model fails, keep the old summary. Record the cost in the usage ledger as normal.
- **Intake routing unchanged:** commands, the workspace question, approvals and so on behave as now. Only the free-text path gains the thread. Intake's own short replies (for example "Which workspace?") and the owner's answers are stored too, so the thread reads naturally.
- **Panel:** `/api/conversation?member=chief&before=<id>&limit=50` returns stored history, newest last, with a "Load earlier" cursor. The command bar's Conversation panel shows the stored history on open, with no change to its look. A "Load earlier" link at the top appears only if there is more.
  - **Coordination:** another builder is editing `CommandBar.tsx` for animations. Keep the frontend change minimal and contained in the panel's data loading and one link, or a small extracted component.
- **New conversation (privacy):** a "New conversation" action in the panel header's "…" menu (or a small button) archives the thread.
  - Messages are kept but marked archived. Nothing is ever deleted without the owner asking.
  - The next message starts a fresh context, while older history stays viewable with "Load earlier".
- **Tests:**
  - persistence across a simulated restart;
  - context injection on the talk, `/api/command` free-text and Telegram paths;
  - the budget and truncation;
  - the summary refresh (fake model) and summary failure;
  - the workspace-switch note;
  - pagination;
  - new conversation;
  - the guard on POSTs.
- **Backup:** back up `data/live/aos.db` before the migration. The main session does this.
- Decision (owner, 2026-11-29): continuous run pre-approved.

**Never:**
- No deletion of messages.
- No key or secret stored in messages.
- No hard-coded product name.
- No git commits.
- No real model calls in tests.

</frozen-after-approval>

## Verification

- Gate green; tsc and vitest green.
- Live: say something, restart, open the panel and see the history; ask a follow-up ("what did I just ask?") and get an answer that uses the earlier context.

- 2026-12-05: closed on the owner's "flush all pending". Code audit: built and tested (pytest 1192, tsc, vitest 223 green). Remaining live/visual checks moved to deferred-work.md.

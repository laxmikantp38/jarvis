---
title: 'Talk directly to each team member in the chat, and they reply in their own thread'
type: 'feature'
created: '2026-11-30'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-persistent-conversation.md'
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-conversational-chat.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner (2026-11-30) said: "I can also directly talk to the team and they can reply to me."

Today:
- `@name text` and `ask name text` already route a message to one member, via intake `_ask_member` → `_route` → `_through_team`, but with `thread=""`.
- The Conversation panel (`frontend/src/components/CommandBar.tsx`) only loads and shows the chief's thread (`/api/conversation?member=chief`).
- So an employee's reply does not appear as a conversation with that person, and the employee does not get their own remembered thread as context.

The assistant's display name is configuration only; never write it in source.

**Approach:** The Conversation panel gets a "talking to" picker (the chief plus the four employees). Each member has one persistent thread, which the persistent-conversation tables already support per member. Messages sent while a member is picked go to that member, carry that member's thread as context, and their replies show in that thread under their name and avatar.

## Boundaries & Constraints

**Always:**

**Picker (UI):**
- At the top of the open Conversation panel: a compact row of 5 round avatar chips, the chief plus the four employees, taken from the overview or team API. Use the existing team avatar images. No hard-coded names.
- The picked chip is highlighted. The panel shows that member's stored thread via `/api/conversation?member=<key>`, with the same "Load earlier", auto-scroll and minimise behaviour as now.
- The pick is remembered in localStorage. The default is the chief.
- The input placeholder reads "Message <name>…".
- Each chip shows an unread dot when that member posted since the owner last viewed their thread.
- While the picked member has a job running from this conversation, show a small "<name> is typing…" line.
- **Opening a member's chat from elsewhere:** the Office employee side panel (`pages/office/Panel.tsx`) and the AI Team employee page get a "Message" button. It opens the conversation panel with that member picked, via a small window event or a shared store. Keep the current look: glass and cyan.

**Sending:**
- `/api/command` accepts an optional `member`. When it is set and not the chief:
  - Commands intake recognises (approve/deny, status, slash words, meeting, and so on) behave exactly as now.
  - Free text goes to that member as if the owner had typed `@<member> <text>`, but with that member's thread, so the reply uses their persistent context.
  - Both the owner's message and the member's reply are stored in that member's thread.
- `@name text` typed in the chief's thread still works. Store the owner line and the reply in the named member's thread, plus a one-line note in the chief's thread ("Sent to <name>"), so nothing disappears.

**Replies:**
- Replies are short and conversational, in the existing conversation-origin style, in that member's voice and role.
- The owner (2026-11-30): "when I talk to them he can reply on my ask just like a real human". Each member's conversation system prompt makes them answer as that person:
  - first person, natural and warm, 1–3 sentences;
  - answer the actual ask first;
  - mention what they are really working on when it is relevant, from real job data and never invented;
  - ask a short follow-up question when the ask is unclear;
  - no robotic phrases ("As an AI…", "Task received", job ids in the text unless asked).
- Their persona (name, role, a line of personality) comes from the team config, not hard-coded.
- Small talk ("how are you?", "what are you doing?") gets a quick, honest, human answer about their real current state, without starting a job when none is needed. If the existing talk path always creates a job, that's fine, as long as the reply reads human.
- Quick answers come back in the same response.
- Long work replies "<name> is on it", then posts the result into the member's thread when it lands. It shows live via the event stream, and the unread dot appears if another thread is open.
- Approval cards raised by that member's job appear in that member's thread, and in the chief's thread as now.

**Telegram:**
- `@name text` already routes. Its reply is prefixed with the member's name, and both lines are stored in that member's thread with channel `telegram`.

**Privacy and separation (unchanged rules, must hold):**
- A business member's context never includes personal (etu) messages.
- The personal creator's thread is never fed to business members.
- The chief may see all.
- Credentials never go into messages.

**Tests:**
- pytest:
  - `/api/command` with `member` stores in the right thread and passes that thread as context (fake model);
  - commands with `member` still route as commands;
  - `@name` from the chief's thread stores in the member thread plus a chief note;
  - the separation rules;
  - the Telegram prefix;
  - the same-origin guard.
- vitest:
  - the picker switches threads and remembers the pick;
  - sending includes `member`;
  - the unread dot;
  - the "Message" button opens the panel with the member picked;
  - the typing line.

**Never:**
- No schema change unless unavoidable; if one is needed, an additive Alembic migration with a backup first.
- No weakening of approval safety.
- No hard-coded product name.
- No new paid providers.
- No git commits, and don't touch the git index.

- Decision (owner, 2026-11-30): build continuously; pick recommended options.

</frozen-after-approval>

## Verification

- `bash scripts/gate.sh` is green, and `npx tsc --noEmit` and `npx vitest run` are green in `frontend/`.
- Live: pick an employee and send "what are you working on?". The reply appears in their thread under their name. Switch back to the chief, then to the employee again, and the history is there. Restart, and it is still there.

- 2026-12-05: closed on the owner's "flush all pending". Code audit: built and tested (pytest 1192, tsc, vitest 223 green). Remaining live/visual checks moved to deferred-work.md.

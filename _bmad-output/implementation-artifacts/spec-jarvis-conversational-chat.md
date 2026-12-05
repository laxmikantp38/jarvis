---
title: 'Chat: short conversational replies, approval buttons in chat, suggestions for unclear prompts'
type: 'feature'
created: '2026-11-29'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-persistent-conversation.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner (2026-11-29) asked for three things:
- "chat shows lots of content to me sometimes; it should show me the minimum content … and this should also be conversational, and suggest me on wrong prompt";
- "to approve anything, there need to be buttons in chat to approve or decline".

Their screenshot shows the problem. The chat dumps a raw approval block ("Waiting on you. Approve? run a command-line command on the PC (id 0dbc904e) target: find /d/projects/ghumr -iname … this is L2 … Reply 'approve <id>' or 'deny <id>'"), and the owner then typed a bare "approve".

The assistant's display name is configuration only.

## Boundaries & Constraints

**Always:**

**Short, conversational replies by default:**
- The chief's and employees' reply style in the conversation becomes short and natural: 1–3 sentences, friendly, plain words. No headers, and no long bullet dumps unless the owner asks for detail.
- Add this to the system prompt used for conversation-origin jobs only. Task outputs, reports and files are unchanged.
- In the chat UI, any message longer than about 400 characters or 6 lines shows a short preview with "Show more", which expands in place. Markdown basics render: bold, lists and links. Raw `**` must not show.

**Approval cards in the chat:**
- A pending approval appears in the conversation as a card, not text:
  - a one-line plain summary, for example "Search your GHUMR folder for reel and audio files?";
  - the risk as a small chip, for example "Changes things outside" or "Can't be undone";
  - **Approve** and **Decline** buttons, plus a "Details" toggle that shows the exact command or target and the expiry.
- The buttons call the existing guarded approve and deny endpoints. The card updates in place to "Approved", "Declined" or "Expired", live via the event stream.
- The one-line summary is produced from the action and target, using a template per tool and level. It does not need a model call. Fall back to the tool's plain label.
- Telegram already has buttons. Make its text use the same short summary, with details in a second line.

**Bare answers:**
- When the owner types or says "approve", "yes", "go ahead", "deny", "no" or "decline" without an id:
  - with exactly one pending approval: act on it, and reply in one short line;
  - with several: reply "Which one?" with a card per pending approval, each with buttons;
  - with none: reply "Nothing is waiting for your approval right now."
- The Request-changes note rules from the Telegram spec still apply.

**Suggestions for unclear or wrong prompts:**
- When intake can't map the text to anything confidently, reply conversationally with 2–3 clickable suggestion chips, for example "Did you mean: Create a GHUMR campaign · Check Railzy site · Show today's plan". Cases that count as unclear:
  - empty or gibberish text;
  - an unknown command word;
  - a workspace not found;
  - an ambiguous member;
  - a typo in a command, such as "stauts" for "status", caught by fuzzy matching.
- Clicking a chip sends that text.
- Suggestions come from the known commands, workspaces and recent intents. They are rule-based, with no model call.
- The workspace question ("Which workspace?") also becomes chips: GHUMR, GHUMR Bazaar, Railzy.

**Message format:**
- Stored conversation messages gain an optional structured `kind` (text, approval, suggestions) and a JSON `payload`: the approval id and summary, or the chip list. Add them as an additive Alembic migration (0018).
- `/api/conversation` returns them, and the UI renders the cards and chips.
- Old text-only messages still render.

**UI:**
- The look stays inside the current Conversation panel style: glass, cyan accents, and the same font.
- Cards and chips are compact.
- Auto-scroll on new cards. The panel was just fixed to auto-scroll on new lines and the owner's own message, and to remember open/closed; keep that.

**Tests:**
- Approval summary templates; bare approve and deny with 0, 1 or many pending approvals.
- Fuzzy command suggestions, including "stauts".
- The workspace chips.
- Structured message round-trip and the migration.
- The UI renders the card, buttons call the endpoints, the card updates on the event, chips send text, and "Show more" works.

**Database:** back up the live DB before 0018. The main session does this.

- Decision (owner, 2026-11-29): continuous run pre-approved.

**Never:**
- No weakening of approval safety: buttons use the same guarded endpoints and expiry.
- No model calls for summaries or suggestions.
- No hard-coded product name.
- No git commits.

</frozen-after-approval>

- 2026-12-05: closed on the owner's "flush all pending". Code audit: built and tested (pytest 1192, tsc, vitest 223 green). Remaining live/visual checks moved to deferred-work.md.

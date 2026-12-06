---
title: 'Jarvis: "call me" on request, and approvals and important messages sent from the assistant''s own Telegram account'
type: 'feature'
created: '2026-12-06'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\implementation-artifacts\spec-jarvis-telegram-voice-and-calls.md'
  - 'D:\projects\jarvis\_bmad-output\implementation-artifacts\spec-jarvis-important-escalation.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner (2026-12-06), from his messages that night:
1. "Use the same Telegram method to message approval or calls, remove the old method."
2. "When I ask Jarvis to call me, he can call me on Telegram with the same method."

**What exists today:**
- Calls come from the assistant's own Telegram user account (kurigram plus py-tgcalls; session in the keyring; `adapters/channel/telegram_caller.py`; verified live, the owner heard Mona).
- Approvals, reports and messages go through the Telegram **bot** (python-telegram-bot, inline Approve/Decline buttons).

**Approach:**
1. **"Call me" on request:**
   - A `telegram.call_owner` tool (L0) for the CEO and Mona, with an optional message. The owner can say, by voice, Telegram or chat: "Jarvis, call me", "call me in 10 minutes" (a one-off routine item with deliver=call), or "Mona, call me about my day".
   - It rings the owner through the caller. When answered, it speaks the message (default: a short status line from the assistant).
   - The call desk limits apply (6/hour, 30/day), and the ON/OFF switch applies. Quiet hours don't apply, because the owner asked.
2. **Account messages: approvals and important messages from the assistant's own account.**
   - A new outbound channel `telegram-account` sends text and voice notes to the owner from the assistant's own Telegram account through the caller's client (connect on demand, send, disconnect; light).
   - Setting `[telegram] sender = "account" | "bot"`. The owner's request makes `account` the default for **approval requests, escalation reminders and important notifications**.
   - **Approvals by reply:** a user account cannot show inline buttons, so an approval message ends with "Reply *yes 1a2b3c* to approve, *no 1a2b3c* to decline, or *changes 1a2b3c: …*". The account also **reads the owner's replies in that one private chat**, polling only while an approval is waiting (every 15 s), and routes them into the existing approval decision path (same checks, same `request.fingerprint` rules, same audit). Anything else he writes there goes to the intake router as a normal message (channel `telegram-account`), with the inbound dedupe.
3. **"Remove the old method":** the bot stays as the fallback for outgoing messages (when the account is not set up or fails) and for inline buttons, which only bots can show. Its outbound use for approvals and important notifications stops while `sender = account` works. Removing the bot integration entirely is not done: the PRD requires preserving it (§2.2, §10, AC-17). This is recorded for the owner to confirm.

Owner decisions (2026-12-06): calls and approvals through the assistant's Telegram account; "call me" on demand.

## Boundaries & Constraints

**Always:**
- The account sends to and reads from **only** the owner's chat (`[telegram_caller] call_target`). It never reads other chats or groups, and never sends to anyone else.
- Approval replies need the exact approval id. Plain "yes" without an id is refused with "which one? reply yes <id>", so nothing gets approved by accident.
- Keep the exact-post approval rules (fingerprint) and audit trail for account approvals.
- Fallback to the bot for any message the account fails to send, logged.
- Polling runs only while approvals are waiting or a reply is expected; otherwise it stops (light, PRD J-24).
- Credentials only from the keyring.

**Never:**
- No inline buttons from the account (Telegram does not allow it). No reading of other chats. No deleting the bot integration.
- No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Call me now | "Jarvis, call me" | Rings now; speaks a status line when answered | Caller not set up: says so, sends a voice note |
| Call me later | "Mona, call me at 6 pm" | One-off routine item, deliver=call | — |
| Approval | new L2 approval | Text from the account with the reply instructions | Account fails: bot card |
| Approve by reply | "yes 1a2b3c" | Approved through the normal path; confirmation reply | Unknown id: "no approval 1a2b3c is waiting" |
| Bare yes | "yes" | "Which one? Reply yes <id>" | Nothing approved |
| Other message | "kya scene hai" in the account chat | Routed to the intake router as an owner message | — |
| Escalation reminder | step 2 or 3 | Sent from the account | — |
| Sender = bot | setting | Today's behaviour | — |

</frozen-after-approval>

## Code Map

- The caller adapter gets `send_text` and `send_voice`, plus `read_new_replies(since)`, on the same lazily-imported client.
- New channel `adapters/channel/telegram_account_channel.py`, registered beside the bot channel. The notifier picks the channel per message kind by `[telegram] sender`.
- Approval reply parsing goes into the existing approval-reply path (the router's approval commands: find `yes/no <id>` handling in `app/intake`), reused.
- The `telegram.call_owner` tool lives with its spec in a small module (watch the catalogue line count); the CEO and Mona get it.
- Tests: fakes for the client; the matrix rows; no real Telegram.

## Tasks & Acceptance

**Execution:**
- [x] caller client: send and read; account channel; sender setting and fallback.
- [x] approval by reply with id; other messages to the intake.
- [x] the call_owner tool and the one-off call reminder.
- [x] tests; full gate.
- [ ] Live: I (the orchestrator) send a test approval from the account and test "call me".

**Acceptance Criteria:**
- Given "Jarvis, call me", then the owner's Telegram rings from the assistant's account within seconds.
- Given an L2 approval, then the owner gets it from the assistant's account, and "yes <id>" approves it through the normal checks.

## Implementation Notes

- Client: `adapters/channel/telegram_account.py` (`AccountClient`): same keychain credentials, client name and lazy kurigram import as the caller, but its own long-lived connection: a small loop thread, `Client(..., in_memory=True, no_updates=True)`, `connect()` + `get_users(call_target)` once, kept while used and closed after 60 s idle (so the username is resolved once per connection, not per poll). `send_text` (plain, `ParseMode.DISABLED`), `send_voice`, `send_file`, `read_new_replies(since)` (incoming text/captions newer than `since`, oldest first, via `get_chat_history(limit=20)`), `latest_id()`. Missing credentials raise `NotSetUp`. Kept beside the caller rather than inside `TelegramCaller`, which is built fresh per call.
- Channel: `adapters/channel/telegram_account_channel.py` (`telegram-account`, `ACCOUNT_CHANNEL` in `ports/channel.py`). A message with approval ids ends with "Reply yes <id> to approve, no <id> to decline, or changes <id>: what to change." (plain text, no bold, so nothing is mangled by markdown). Any failed send (text, voice note, file) goes through the fallback (the rate-limited bot, else the console) and is logged ("not set up" once). Polling: a thread every 15 s, only while an approval is pending (`approvals_waiting`) or for 10 minutes after the account or he wrote; it stops itself otherwise. Each message goes to the host's one inbound path with its id (inbound dedupe) and, when it replies to one of our last 50 messages, that text as `reply_to_text` (escalation `replied`). The last read id is kept in `state/telegram-account-last-read`; the very first read starts from the newest message, not old history.
- Sender: `[telegram] sender = "account" | "bot"` (default account). The account channel exists only live, with sender=account and `[telegram_caller] enabled` + `call_target`. `ChannelNotifier(account=...)` tries it first for IMPORTANT and CRITICAL requests (every escalation reminder, voice reminder, "still waiting" text and watchdog/back-on notice), bot behind it; NORMAL stays with the bot. `TeamNotify`: approvals go account first, then the bot (with buttons); results keep to the channel he used, else the bot; a channel that does not deliver hands the message on. `_channels_for` moved to `entrypoints/service/channel_wiring.py` (wiring.py was at the line cap); `wiring._channels_for` still works.
- Replies: `yes <id>` / `no <id>` / `approve|deny <id>` use the existing router decision path (`executor.decide`, via `Channel.TELEGRAM` so the chat rules and audit apply). A bare yes/no on the account never acts: "Which one? Reply yes <id>." with the open requests (`bare_decision`). `changes <id>: note` in one message refuses and sends the job back with the note (`slash.changes_with_note`, the same `send_changes`); `changes <id>` alone still asks for the note. `slash.decision` now also treats `yes|no <8-hex id>` and the note form as decisions, so they are never swallowed as a pending changes note. Unknown id: "No approval <id> is waiting." (executor wording changed).
- Call me: `telegram.call_owner` (L0, `app/notification/call_owner_tool.py`, optional message/at/date/in_minutes), held by the CEO and Mona, blocked in evaluations (`EVAL_BLOCKED`) so an eval can never ring his phone. Now: a CRITICAL call request through `ChannelNotifier.call_now` (quiet hours and modes do not apply; the switch does; the call desk limits do): `entrypoints/service/call_wiring.py`. `CallDesk.refusal()` / `ChannelNotifier.call_refusal()` let the tool say "caller not set up" or "limit reached" while the desk sends the voice note. Later: a one-off routine item through `RoutineAdd` with deliver=call, title "You asked for a call". Default words: a status line with the number of approvals waiting.
- Not done: no removal of the bot integration (PRD); voice notes he sends to the account are not transcribed (text only); the account does not mark messages read.

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`, `ruff check src tests`, `mypy src`: expected clean

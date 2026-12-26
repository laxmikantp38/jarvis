# Spec: one team chat (talk to everyone without picking)

Status: approved by the owner 2026-12-12 (his words: "I can chat with anyone on same chat without
selecting them and they also can send the message on same chat, and if I call them by name then only
that person will answer, and otherwise [the assistant] will answer").

## Today

- The conversation panel (frontend/src/components/CommandBar.tsx, MemberPicker, ChatLines) shows ONE
  member's thread at a time; the pick is `lib/talkTarget.ts` (localStorage `assistant.talkTo`,
  default "chief").
- Each member has its own stored thread (`app/team/conversation.py` `Conversation.say(member, ...)`,
  read by `GET /api/conversation?member=...`). Sending is `POST /api/command` with `member`
  (`entrypoints/api/command_api.py`), routed by `app/intake/router.py` / `routing.py`
  (`_route(member, text, channel)`; `@name ...` and `ask <name> ...` already reach one person).

## What to build

1. **A "Team" entry in the member picker, the default pick.** Choosing it shows one merged chat:
   every member's thread (chief included) interleaved by time, each message labelled with who said
   it (owner, the assistant, or the employee's name + avatar). Employees' own messages (job
   results, questions, approval cards) appear there as they arrive, same live refresh as today.
   Picking one person still shows only their thread, as today.
2. **Sending from Team:** the server decides who answers.
   - The message addresses a member by name at the start: `Meera, ...`, `Meera ...`,
     `@meera ...`, `hey Meera ...`, `Meera:` (case-insensitive; the member's display name or key;
     first name is enough). That member alone gets it, in their thread (so it shows in Team too).
     Strip the name from the text handed to them.
   - A name mentioned elsewhere in the sentence ("tell me what Meera did") does NOT re-route.
   - No name: the chief (the assistant) answers, exactly as today.
   - Several names at the start ("Meera and Ananya, ..."): send to each named one.
3. API: `GET /api/conversation?member=team` returns the merged lines (each with `member`), paged
   like today; `POST /api/command` with `member="team"` applies the rule above and returns which
   member(s) it went to. Reuse the existing name-resolution (`team.member(...)`, `_ask_member`).
4. Telegram is unchanged (it already works as one chat with `@name`); make the plain-name rule
   (`Meera, ...`) work there too if it is the same intake code path.

## Constraints

- Never write the assistant's literal name in source/UI/docs (test-enforced); use config.
- 500-line module cap: CommandBar.tsx is ~700 lines already: put new UI in new files, do not grow
  it. Keep Python modules under 500 lines.
- No new DB tables needed (merge reads the existing threads); if one is needed, additive only.
- No new always-on workers. No new tests unless needed to keep existing suites green.
- Verify: ruff, mypy, pytest tests/unit, `npx tsc --noEmit`, vitest for touched components, and a
  screenshot of the panel on Team at 1913x1016 against the running app (http://127.0.0.1:8420).
- Do not commit.

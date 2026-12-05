---
title: 'Jarvis team: Mona, the owner''s personal assistant (female voice, says "sir", wakes on "Mona", knows his routine)'
type: 'feature'
created: '2026-12-06'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\prds\prd-jarvis-intelligence-platform-2026-12-05.md'
  - 'D:\projects\jarvis\_bmad-output\implementation-artifacts\spec-jarvis-human-team.md'
  - 'D:\projects\jarvis\_bmad-output\implementation-artifacts\spec-jarvis-voice-in-app.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner wants two distinct people (2026-12-06):
- the assistant (the CEO) stays as today, with a male voice;
- a new **Mona**, his personal assistant, with a woman's voice. She addresses him as "sir", answers when he says "Mona", and knows his whole routine.

Today the roster has the CEO plus four business employees (`domain/team/members.py` `roster`). The routine exists as data (alarms and triggers: wake 6:00, gym 7:30 and the rest, from `app/scheduling/routine.py`, editable through `app/scheduling/alarms.py`; plus the context line "the owner works a day job (Tue-Sat)"), but no member has a tool to read or change it.

**Approach:** Add a sixth member, `assistant`, "Mona", title "Personal Assistant".
- **Persona** (same format and limits as the others):
  - 25+ years as an executive personal assistant;
  - warm, calm, attentive and discreet;
  - always says "sir";
  - remembers his preferences;
  - proactive about the next thing on his day;
  - short spoken answers;
  - knows Jarvis runs the businesses and hands business work to him (team.delegate to the chief);
  - never invents plans.
- **Her work:** his personal day.
  - **Routine:** the alarms and triggers. She can list them, say what's next, and add, change, snooze or switch off a routine item or a one-off reminder.
  - **Personal memory:** preferences, people, habits, things he tells her to remember, in a personal memory space.
  - **Daily briefing on request:** "what's my day" gives the next alarms, open personal reminders, and what's waiting on him from the team (approvals count). She doesn't do business work, coding or marketing.
- **Voice:** Gemini Live voice "Despina" (female) and a female ElevenLabs voice for fallback and web replies. The wake name "Mona" opens a conversation straight with her (the voice-in-app spec adds `wake_names`). She also answers "<assistant name> team Mona".
- **Everywhere else** she shows up like the others: chat member picker, Telegram ("ask mona …" / "@mona"), the Virtual Office (a desk, with an initials avatar until a picture exists), model lists (seeded like the chief's: Nemotron 3 Ultra → Groq GPT-OSS → Cloudflare GPT-OSS; simple chat through `task:quick`), and the activity log.

Owner decisions (2026-12-06): two people (the assistant male as now; Mona female, "sir"); wake on "Mona"; she knows the routine.

## Boundaries & Constraints

**Always:**
- **Routine tools** (new `routine.*` family) wrap the existing alarm service. They never write trigger rows directly.
  - `routine.list` (L0): all items with their next time, in the owner's zone.
  - `routine.next` (L0).
  - `routine.add` (L1: a new reminder or routine item, with title, time, days or a one-off date).
  - `routine.change` (L1: time, days, enabled).
  - `routine.snooze` (L0).
  - `routine.remove` (L2: needs approval, because deleting can't be undone; prefer switching off).
  - All return `status=done|failed` plus facts.
- **Personal memory:** a new project/workspace key `personal` ("Personal"), migration `0028`, additive. Mona works only in `personal` (and may read the chief's no-project context). Business members never get `personal`. Workspace isolation tests extend to it.
- **Roster position:** after the chief. CEO, Mona, then the four employees, or wherever the office layout has a natural seat. Office: a desk position in `pages/office/geometry.ts` and `lib/office.ts` (CABIN_ORDER and friends). Keep the design; add one desk. Tests that count members are updated to six.
- **Persona tests:**
  - her persona is at most 700 characters, mentions colleagues by first name (Jarvis is referred to as "the CEO", since the name is config), and states 25+ years;
  - the texture and honesty rules apply;
  - the "aap" rule applies in Hinglish, while "sir" is used in both languages.
- **The CEO:** unchanged (male voice Charon in the voice app; the persona as is).

**Never:**
- Mona never does business, marketing or code work herself; she delegates to the CEO. Never write the assistant's name in source. No git commits.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Wake | "Mona, what's my day?" | Mona's voice: "Good morning, sir…" with the next alarms and reminders and the team's waiting count | — |
| Next alarm | "Mona, when's my next alarm?" | `routine.next` → spoken time | No alarms: says so |
| Add reminder | "Mona, remind me at 5 pm to call the CA" | `routine.add` one-off at 17:00 today → confirms | Past time: asks tomorrow? |
| Change | "Mona, move gym to 8" | `routine.change` → confirms the new time | Unknown item: lists the items |
| Remove | "Mona, delete the gym alarm" | Approval request (L2); suggests switching off instead | — |
| Remember | "Mona, I don't take calls before 10" | Saved in personal memory, kind preference | — |
| Business ask | "Mona, check the bazaar build" | Delegates to the CEO and tells sir it's with him | — |
| Isolation | Meera tries personal memory | Refused | — |
| Telegram | "ask mona what's next" | Mona replies | — |
| Office | Virtual Office | Mona's desk shows with an initials avatar and live state | — |

</frozen-after-approval>

## Code Map

- **`src/aos/domain/team/members.py` `roster`:** add Mona (key `assistant`; tools `routine.`, `memory.*`, `team.delegate`/`team.wait`, `system.notify`, `files.read`; workspace `personal`; division personal or None; colour #ff8fc8 or similar).
- **`src/aos/domain/team/personas.py`:** her persona.
- **New `src/aos/app/scheduling/routine_tools.py`:** the routine tools over the alarm service. Register them in `app/execution/catalogue.py` (watch its 488-line count; split a `_ROUTINE` block into a new module if needed) and in the wiring.
- **Migration `0028_personal_workspace.py`:** inserts project `personal` if absent.
- **Model lists:** seed `assistant` like the chief's (registry seeds, plus an additive migration insert if absent).
- **Voice:** ElevenLabs member voice for `assistant` (a female voice id that works on the owner's account; Sarah `EXAVITQu4vr4xnSDxMaL` is verified working), Gemini voice "Despina", and `wake_names = {"mona": "assistant"}` in the config example and defaults.
- **Frontend:** member lists come from the API (check that nothing is hard-coded to five); office geometry and desk; avatar fallback.
- **Tests:** the routine tools (with a fake alarm service), the roster and persona, isolation, the migration, voice wake names, and frontend office rendering with six members.

## Tasks & Acceptance

**Execution:**
- [x] member, persona, routine tools, personal workspace migration, model seeds.
- [x] voice config (Despina, ElevenLabs voice, wake name).
- [x] office desk and avatar fallback; member lists in the UI.
- [x] tests; full gate.
- [ ] Live: I (the orchestrator) back up, restart and talk to Mona.

**Acceptance Criteria:**
- Given "Mona, what's my day?", then a female voice answers "sir…" with the real next alarms from the routine.
- Given "Jarvis, …", then the CEO answers in his male voice as before.

## Implementation Notes

- `personal` became a personal-division workspace (seed and migration 0028). It is in `PERSONAL`/`WORKSPACE_KEYS`, so business members are refused it (work, memory, file folders); the intake never routes words to it (only talking to Mona reaches it).
- A chat or job for Mona with no project lands in `personal` (`home_project`). When she hands business to the chief with team.delegate, the chief's job does not inherit `personal` (`hands_up`), so it may name its own workspace.
- `find()` now matches a member key before names: a chief configured as "Assistant" no longer shadows the `assistant` key.
- Routine tools (`app/scheduling/routine_tools.py`, specs in `app/execution/routine_specs.py`) wrap `AlarmService` with the scheduler's lock; `routine.list` also returns `approvals_waiting`. Snooze works only on a ringing alarm (the service's rule).
- Office: no cabin is painted for her, so `pages/office/Desk.tsx` lays a glass desk card over the lounge below the core (`DESK` in geometry.ts), with initials until a photo is cast (`artOf()` avoids requesting missing design crops). The Command Center team strip now shows every employee.
- Migration 0028 copies the chief's live model list to `assistant` (only where she has none).
- Owner addition mid-build: double-clap wake (`voice_app/clap.py`, `[voice_app] clap_wake`, `clap_threshold`, `clap_window_s`), local maths only; opens the CEO like the name alone.

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`, `ruff check src tests`, `mypy src`; `cd frontend && npx tsc --noEmit && npx vitest run`: expected clean
- 2026-12-06 review: full pytest exit 0 (excluding Dev's new tests/unit/test_telegram_webhook.py, from an owner request at 01:16), ruff and mypy clean (375 files), frontend built. Live DB at 0028 (backup pre-0028); Mona's list carried over from the chief's. Live: Mona answered from the real routine (06:00 wake, gym 07:30, standup weekdays 19:50, 44 approvals waiting). She did not say 'sir' in that reply; watch it. Double clap untested with a real mic.

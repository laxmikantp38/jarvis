---
title: 'Jarvis: the owner can mark a reply good or poor, or correct it, and the team learns from it'
type: 'feature'
created: '2026-12-05'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\prds\prd-jarvis-intelligence-platform-2026-12-05.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** PRD §8.4, §17 and J-16 say corrections, "poor" marks and added context are stored with their context and workspace and used to improve later work. Today the owner cannot rate or correct a reply anywhere: not in the UI, Telegram or the API. The only "feedback" is "request changes" on an approval, which is not stored. Mistakes repeat because nothing remembers them.

**Approach:**
- **Rating:** a 👍 / 👎 under each employee reply in the chat. 👎 asks for an optional one-line "what was wrong". Telegram gets the same: inline buttons under an employee's final reply, or replying `/poor <why>` to a message.
- **Storage:** each rating is stored with the member, workspace, job id, the request, the reply excerpt, the reason and the time.
- **Learning:**
  - A 👎 with a reason becomes a memory entry of kind `failed`, in that workspace (or the member's general lessons when there is none).
  - A correction ("no, the price rule is X") becomes kind `decision`, marked as an owner instruction.
  - The relevance-aware brief (1c `context_for`) then retrieves these lessons for related requests. In the brief, an owner instruction is labelled as such and outranks older memory (PRD §17).
- **Visibility:** an AI Control Center or Reports panel shows the correction rate per member (👎 / total rated) over 7 and 30 days.
- **No silent changes:** prompts, tools, permissions and model settings never change automatically (PRD §8.4).

Owner decisions (2026-12-05): continuous run pre-approved; light on resources.

## Boundaries & Constraints

**Always:**
- **Storage:** a new table `reply_feedback(id, member, project, job_id, conversation_message_id, rating "good"|"poor", reason, request_excerpt, reply_excerpt, created_at)`, migration `0026`, additive only.
- **Turning feedback into memory:**
  - A 👎 with a reason writes one memory entry through `ProjectMemory.remember`, kind `failed`, text "Owner marked poor: <reason> (asked: <request excerpt ≤ 120 chars>)", source `owner`. Duplicates are skipped by the existing rule.
  - A 👍 writes nothing to memory, only the table.
  - A 👎 without a reason writes only the table.
- **Owner instructions outrank memory:** in the relevance brief, entries from source `owner` are labelled "(owner instruction)". The brief says newer owner instructions outrank older notes. No other ranking change.
- **Telegram:**
  - the final reply of a top-level job gets two inline buttons (👍 👎); 👎 then asks "What was wrong? (one line, or skip)";
  - replying `/poor <reason>` to any bot message works too;
  - existing idempotency (the inbound dedupe) covers button callbacks.
- **UI:** small 👍 / 👎 icons on hover under employee replies in `ChatLines`. 👎 opens a one-line input. Ratings are sent to `POST /api/feedback`.
- **Stats:** `GET /api/feedback/stats` → per member: rated, poor, poor rate for 7 and 30 days, latest 5 reasons. Shown in AI Control Center → a new "Feedback" tab, or a section in Usage.

**Never:**
- Never change prompts, tools, permissions or model lists automatically. Never put the owner's private chat text into another workspace's memory. A no-project lesson goes to the member's own scope: use the job's project; if none, use the chief's general workspace if one exists, else table only.
- No new model call. No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| 👍 in UI | owner taps 👍 on Meera's reply | Row stored, rating good | — |
| 👎 with reason | "don't put prices on GHUMR posts" | Row stored; ghumr memory entry kind failed, source owner | Duplicate memory skipped |
| 👎 no reason | owner skips | Row only | — |
| Later related job | Meera plans a GHUMR post | Her brief shows the lesson labelled "(owner instruction)" | — |
| Telegram button | 👎 on a final reply | Asks for a reason; stores the row on answer or skip | Duplicate callback ignored |
| `/poor` reply | reply to a bot message "/poor too long" | Row stored for that message's member and job | Unknown message: polite "I can't tell which reply that was" |
| Stats | GET stats | Per member counts and rates for 7 and 30 days | — |
| Cross-workspace | 👎 on a bazaar job | Memory goes only to bazaar | — |

</frozen-after-approval>

## Code Map

- `migrations/versions/0026_reply_feedback.py`; table in `adapters/persistence/sqlite/models.py`; repository and port (`ports/persistence/feedback.py`, `adapters/persistence/sqlite/feedback_repository.py`).
- New `src/aos/app/feedback/service.py`: `record(...)`, which turns feedback into a memory entry via `ProjectMemory`, and `stats(...)`.
- `src/aos/app/work/project_memory.py` `context_for`: the "(owner instruction)" label for source `owner`, and the outrank line.
- Telegram: `src/aos/adapters/channel/telegram_channel.py` (inline keyboard on final job replies, callback handling) and `app/intake/router.py` / `slash.py` (`/poor`). Find how approval buttons are done today and follow that pattern. Map a message to its job through the conversation store (`conversation_message.job_id`).
- API `src/aos/entrypoints/api/` (new `feedback_api.py`, registered like the others). Frontend: `components/ChatLines.tsx` (or where employee lines render), `lib/api.ts`, and an AI Control Center tab (`pages/AiControl.tsx`).
- Mind the 500-line cap (team.py, router.py): put new logic in new modules.

## Tasks & Acceptance

**Execution:**
- [ ] table, migration 0026, repository.
- [ ] feedback service turning feedback into memory, and stats; the context_for label.
- [ ] API, UI icons and input, AI Control Center Feedback tab.
- [ ] Telegram buttons and `/poor`.
- [ ] tests: one per matrix row; frontend test for the icons.
- [ ] Live: I (the orchestrator) back up, restart and try it. Do not touch `data/live`, run live evals or restart services yourself.

**Acceptance Criteria:**
- Given a 👎 with reason "no prices on GHUMR creative" on Meera's ghumr reply, when Meera later gets a ghumr post job, then her brief contains that lesson labelled "(owner instruction)".
- Given 10 rated replies with 3 poor, when stats are read, then that member shows 30% poor.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`: expected all pass
- `.venv\Scripts\python.exe -m ruff check src tests` and `-m mypy src`: expected clean
- `cd frontend && npx tsc --noEmit && npx vitest run`: expected clean
- 2026-12-05 review: full pytest green, ruff clean, mypy clean (344 files), frontend build OK. Live from the 22:25 restart; DB migrated to 0027 (backups pre-0026, pre-0027). Live APIs answer (/api/activity lists real lifecycles, /api/feedback/stats, /api/eval/runs).
- Fix after review: after a 👎 on Telegram, a one-line message is the reason unless it reads as a request (level ≥ 3) and does not start like a critique (CRITIQUE prefixes: don't, too, not, wrong, should, galat, mat…). The window was cut to 3 minutes. A no-workspace lesson is table-only (no 'general' project exists).

---
title: 'Jarvis gateway 2b: switch an employee''s model from chat for a while, and restore earlier model lists'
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

**Problem:** The owner can set each employee's model list only in the AI Control Center, and only permanently (PRD §6.4, §6.6, J-05). From Telegram or the chat there is no way to say "use Mistral for the CTO for the next two hours", or to go back to automatic. Changing a list overwrites the old one with no record, so a bad change cannot be undone.

**Approach:**
- A temporary override per employee puts one chosen model first on that employee's list until it expires or is cleared. Everything else about the employee stays the same: their list as fallback, conversation, memory, tools, permissions and running jobs.
- It is set from chat with `/model`, and seen and cleared in the AI Control Center.
- Every change to a model list (an employee's, `default`, `task:vision` or `task:verify`) is saved to a history, and any earlier version can be restored with one click.
- Per-task lists for quick chat, coding and reasoning wait for intent routing. They are not part of this spec.

Owner decisions (2026-12-05): NVIDIA free; light on resources; continuous run pre-approved.

## Boundaries & Constraints

**Always:**
- Light on this PC: overrides are read when the ladder builds its rungs, which it already does on every call. An expired override is simply ignored and deleted the next time it is read. No timer and no thread.
- Command forms, answered by the intake router like the other slash commands:
  - `/model`: show each employee's first model and any active override with its expiry.
  - `/model <employee> <model> [for <n>h|<n>m]`: set an override (default 4 hours, at most 24).
  - `/model <employee> auto`: clear one employee's override.
  - `/model auto`: clear every override.
  - `<employee>` matches the member key, first name or title word (chief/ceo, engineer/cto/dev, qa/ananya, manager/meera, producer/zoya). `<model>` matches a model's label or model id, ignoring case, by substring.
  - An ambiguous or unknown name gets a reply listing the choices. A disabled model or provider, or a model without chat, is refused with the reason.
- The override goes first, then the employee's own list without duplicates. The breaker, fallback note and image routing apply as today. If the override model is cooling or fails, the employee's list answers and the fallback note says so.
- Overrides persist across restarts: table `model_override(member PK, model_ref, expires_at, set_at)`.
- History: table `ai_assignment_history(id, member, refs JSON text, changed_at, source)`. The list as it was before a change is written on every `set_assignments` (source "control center", "restore" or "seed"), plus one row per list at migration time. A restore replaces the current list after validating that each ref still exists. Missing refs are skipped and named in the reply. History keeps the newest 50 rows per list.
- API: `GET /api/ai/overrides`, `DELETE /api/ai/overrides/{member}`, `GET /api/ai/history?member=`, `POST /api/ai/history/{id}/restore`. All are behind the same guard as the other AI routes.
- AI Control Center: on the employee-list page, show an active override as a chip with the expiry and a clear button, and a "History" disclosure per list with Restore buttons. Keep the existing design.
- Add `("model", "Switch an employee's model for a while")` to `SLASH_COMMANDS` so Telegram's menu shows it.

**Never:**
- Never change the employee's saved list through `/model`, only the override. Never interrupt a running job: the override applies from that employee's next model call.
- No new provider or paid model, no per-task routing, no git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Show | `/model` | One line per employee: first model, plus "override: X until 20:15" when set | — |
| Set | `/model cto mistral for 2h` | Override engineer → Mistral Large 4 until now+2h; reply confirms with the expiry | — |
| Next call | engineer's next job | Mistral is tried first; Kimi and the rest follow as fallback | — |
| Expired | now past expires_at | The override is ignored and deleted; the list is as saved | — |
| Clear one / all | `/model cto auto` / `/model auto` | Override(s) removed; reply confirms | — |
| Ambiguous model | `/model cto nemotron` (two matches) | Reply lists the matches; nothing set | — |
| Disabled model | override target disabled | Refused with the reason | — |
| Override failing | Mistral cooling or failing | The employee's list answers; fallback note names it | — |
| List change | owner saves a new list for qa | The previous list is written to history (source "control center") | — |
| Restore | `POST /api/ai/history/{id}/restore` | That version becomes current; the replaced one is written to history (source "restore") | Unknown refs skipped and reported |
| Restart | service restarted with an active override | Override still active until expiry | — |

</frozen-after-approval>

## Code Map

- `src/aos/domain/ai/registry.py`: an `Override` dataclass (member, model_ref, expires_at, set_at) and a `HistoryEntry`.
- `src/aos/ports/persistence/ai.py` and `adapters/persistence/sqlite/ai_repository.py` + `models.py`: override get/set/delete/all, and history add/list/get/prune. `set_assignments` writes history through the registry (keep the repository dumb: the registry calls `add_history` before `set_assignments`).
- `migrations/versions/0024_model_override_and_history.py`: both tables, plus a snapshot row per current list. It only adds things.
- `src/aos/app/ai/registry.py`:
  - `ladder(member)` puts an active override's rung first.
  - New methods: `set_override(member, model_query, minutes, now)`, `clear_override(member | None)`, `overrides(now)`, `history(member)`, `restore(history_id)`.
  - Matching helpers go in `app/ai/parse.py` or a new small module if registry.py nears 500 lines.
  - The registry needs a clock (`now`), injected like the others.
- `src/aos/app/intake/router.py` (`_slash` reads around line 330, 455 lines) and `app/intake/slash.py`: the `/model` command, with its parsing and reply text in a new `app/intake/model_command.py` to keep router.py small. Find how the router reaches the AI registry. If it cannot today, inject a narrow callable or protocol through the router's wiring.
- `src/aos/ports/channel.py` `SLASH_COMMANDS`: add `model`.
- `src/aos/entrypoints/api/ai_api.py`: the four routes, and the overrides in the employees payload.
- `frontend/src/pages/ai/AgentModels.tsx` (and its API client): the override chip and clear button, and history with Restore.

## Tasks & Acceptance

**Execution:**
- [ ] domain, ports, repository, models and migration 0024.
- [ ] registry: the override in the ladder, set/clear/list, history write on every list change, restore.
- [ ] `/model` command and `SLASH_COMMANDS`.
- [ ] API routes and the frontend chip, clear button and history.
- [ ] tests: one per matrix row (fake clock), plus the router reply text.
- [ ] Live: I (the orchestrator) back up, restart and try `/model` on the live API. Do not touch `data/live` yourself.

**Acceptance Criteria:**
- Given `/model cto mistral for 2h`, when the engineer's next call happens, then the ledger shows Mistral Large 4 answering, and after 2 h (fake clock) Kimi is first again.
- Given a changed qa list, when the owner restores the previous version, then the qa list is exactly as before, and both versions remain in history.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`: expected all pass
- `.venv\Scripts\python.exe -m ruff check src tests` and `-m mypy src`: expected clean
- `cd frontend && npx tsc --noEmit && npx vitest run`: expected clean

**Manual checks:**
- Back up `data/live/aos.db` before the live migration.
- 2026-12-05 review: only the expected files changed (the builder's `ruff format` touched nothing else). Full pytest green, ruff clean, mypy clean (318 files), tsc clean; the builder reported vitest 225 passing. The live DB was migrated to 0024 at the 19:08 restart (backup `backups/pre-0024/`, taken 18:27; only usage and eval rows were added since). Seven lists were written to history with source "seed". Startup took about 4 minutes this time.
- Live `/model` via `POST /api/command`: listing, `/model cto mistral for 1m` (override until 19:13), the ambiguous "nemotron" (lists both Nemotron models, sets nothing) and `/model cto auto` all worked. No override is left active.

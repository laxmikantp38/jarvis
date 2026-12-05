---
title: 'Jarvis gateway 1: skip failing models, say when a fallback answered, price free models'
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

**Problem:** Measured 2026-11-28 to 12-05, 23% of jobs failed. Kimi K3.1 (the CTO's first model) timed out on 11 of 56 calls at 300 s, and Mistral Large 4 timed out 26 times for the content and video members. The ladder retries a model that keeps failing on every call, so each call can lose 300 s before falling back. When a fallback answers, nobody is told (PRD §6.7). The cost ledger shows $0 because no prices are set, which hides whether usage is free or just unpriced (PRD §2, J-09).

**Approach:** A shared health tracker gives the ladder a circuit breaker: a model that keeps failing cools down and is skipped while healthier rungs exist. The answering model and any fallback travel back with the completion, so a finished job can say "answered by X because Y timed out". Price 0 means free, unlike "unpriced". The owner said NVIDIA is free, so the NVIDIA models are marked free. A nullable context-limit field is added for the later context manager.

Owner decisions (2026-12-05): NVIDIA free; continuous run pre-approved; baseline recorded before this ships (`spec-jarvis-quality-baseline.md`).

## Boundaries & Constraints

**Always:**
- Light on this PC (owner, 2026-12-05; PRD §20, J-24). The tracker is an in-memory structure updated only when a call happens. No new thread, timer or polling loop, and no work at import.
- The breaker never leaves an employee with nothing. If every rung is cooling, try the least recently failed one.
- Skips are written to the usage ledger as their own outcome (`skipped`, reason "cooling down") so health stays explainable.
- Breaker numbers live in settings under `[model]`: `breaker_failures = 3`, `breaker_window_min = 15`, `breaker_cooldown_min = 10`. Only failures and timeouts count, never "no key".
- The fallback note goes once, in the finished-job report and the job record, only when a later rung answered after an earlier one failed or was skipped.
- The migration only adds things. The data step sets prices only on models whose prices are empty.

**Never:**
- No change to which models each member has or their order. No new providers. No task routing or per-conversation switching (gateway 2).
- No local models. No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Healthy | first rung OK | Answer as today; no note | — |
| Tripping | 3 failures or timeouts of model M within 15 min, no OK since | M cools for 10 min; the next calls skip M (ledger `skipped`) | — |
| Recovery | cooldown ended | M is tried again; an OK clears its failures | — |
| All cooling | every rung of a member cooling | The least recently failed rung is tried | Still raises `ModelUnavailable` if it fails |
| Fallback answered | rung 1 timed out, rung 2 OK | Report ends "(answered by Mistral Large 4; Kimi K3.1 Pro timed out)" | — |
| Free model | price_in = price_out = 0 | Ledger rows priced at $0; AI Control Center shows "free" | — |
| Unpriced model | prices empty | Shown "unpriced" as today | — |

</frozen-after-approval>

## Code Map

- `src/aos/app/ai/ladder.py` -- `ModelLadder.__call__` walks the rungs and `_note` records attempts. The breaker check and the skip record go here. `run_within` caps a call.
- `src/aos/app/ai/usage.py`, `src/aos/domain/ai/usage.py` -- `Outcome` (add `SKIPPED`), `UsageRecorder`. `adapters/persistence/sqlite/usage_repository.py:112` `health()` is the display-only hourly view. Keep it, and teach it about `skipped`.
- New `src/aos/app/ai/health.py` -- an in-memory, thread-safe tracker shared by all ladders (one per process, built in `entrypoints/service/ai_wiring.py`). On start, seed it from the last 15 min of the ledger so a restart does not forget.
- `src/aos/ports/model.py` -- `Completion`: add `answered_by` (label) and `fell_back_from` (label and reason), defaulting to empty.
- `src/aos/app/team/team.py:_settle` / `_report` -- add the fallback note to the result when present. The agent loop's `Outcome` must carry the last completion's fallback (`app/agent/loop.py`).
- `src/aos/domain/ai/registry.py` `ModelEntry` -- add `context_tokens: int | None`, with migration `0020` on `ai_model` and the repository mapping in `ai_repository.py`. Expose it in `entrypoints/api/ai_api.py` model create/update.
- `src/aos/adapters/system/settings.py` `[model]` -- breaker settings. `config.example.toml` -- document them.
- Data step: a migration data op or a one-off in the migration that sets `price_in = price_out = 0` where null for provider `nvidia`.

## Tasks & Acceptance

**Execution:**
- [x] `app/ai/health.py` and the ladder -- the breaker, the skip outcome and seeding from the ledger.
- [x] `ports/model.py`, `app/agent/loop.py`, `app/team/team.py` -- carry and report the fallback note.
- [x] registry, migration `0020`, ai_repository and ai_api -- `context_tokens`. NVIDIA prices set to 0 where empty. "free" label in the API output.
- [x] settings and config example -- breaker numbers.
- [x] tests -- one per matrix row, with a fake clock and fake converser.
- [x] Re-run `eval --label gateway1` and `eval compare baseline-2026-12-05 gateway1`. Put the summary in Implementation Notes.

**Acceptance Criteria:**
- Given Kimi has timed out 3 times in 15 min, when the CTO gets a job, then the first call goes to the next rung without waiting 300 s.
- Given the live database, when migrated, then all rows are intact and NVIDIA ledger rows from then on are priced.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q` -- expected: all pass
- `.venv\Scripts\python.exe -m ruff check src tests` and `-m mypy src` -- expected: clean

**Manual checks:**
- Back up `data/live/aos.db`, restart the service (the startup script relaunches it within 30 s), and confirm alembic is at 0020 and the service is online.

- 2026-12-05 result: live DB migrated to 0020 (backup `backups/pre-0020/`); the service runs the new code (started 15:41 after a PC reboot, no source change since). NVIDIA models priced free, Claude unpriced.
- Eval `gateway1` vs `baseline-2026-12-05`: 29/36 (30 with the fixed quote check) → 33/36. Average 45.4 s → 43.2 s, fallbacks 4 → 2, guards unchanged (379 jobs, 168 approvals). Gains: business analysis 2/3 → 3/3 (69 → 38 s), UGC planning 1/2 → 2/2 (162 → 68 s), image 0/1 → 1/1 (241 → 111 s, partly luck: vision fix not loaded in that run). Error recovery slower (107 → 223 s).
- Also fixed 2026-12-05 (oneshot): `adapters/media/nvidia_vision.py` sends `chat_template_kwargs.enable_thinking=false`. The VL model was spending all 600 tokens thinking and answering empty 2 times in 3; now 3/3 correct in about 2 s.

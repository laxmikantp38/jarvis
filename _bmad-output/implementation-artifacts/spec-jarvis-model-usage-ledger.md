---
title: 'Assistant model usage and cost ledger, model health, per-model timeouts'
type: 'feature'
created: '2026-11-28'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
baseline_tree: 'f43cc049b03447f441ebe2c30b9b5d40c89603e5' # working-tree snapshot (repo had uncommitted work); diff against this
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\AUDIT-AND-PLAN.md'
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-ai-control-center.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The assistant (repo `D:\projects\jarvis`; its display name is configuration only — never write it in source, docs or UI text) now routes each employee through its own model list (`app/ai/ladder.py`), but nothing records which model answered, how many tokens it used, how long it took, what it cost, or whether a model is healthy. A slow model (Kimi took ~3.5 min for one line) also holds a turn for up to 10 minutes before the backup is tried.

**Approach:** Record every model attempt in a `model_usage` table, show today's usage and cost and each model's health, give each model a configurable timeout, and make the office "ready" light reflect the employees' own lists.

## Boundaries & Constraints

**Always:**
- One `model_usage` row per attempt the ladder makes, including failures and rungs skipped for a missing key: at (UTC), member, job id (from the team's current-job context, empty when none), provider id, model id, outcome (`ok` / `failed` / `no_key` / `timeout`), error text (short, key-redacted), latency ms, input tokens, output tokens, cost USD, and `fallback_from` (the model tried just before, if any). The global-model path (no list) also records a row with provider `global`.
- Cost = tokens x the model's registry prices (USD per 1M input/output); no price means cost 0 and the row says `priced=false`. Never invent prices.
- Each registry model gets an optional timeout in seconds (default 300, range 10-1800), editable on `/ai`; the adapter call for that rung uses it, and a timeout counts as a failure that moves to the next rung. Retries inside the adapter stay but never exceed the rung's timeout in total.
- `/ai` gains a Usage section: today's totals (calls, tokens, cost) per employee and per model, the last 20 attempts, and per model: last outcome, last success time, failures in the last hour, and whether its provider's model listing (cached 10 min, from the existing probe) includes it.
- `GET /api/models` returns that health as JSON. `/api/state` gains `usage` {calls, tokens, cost_usd} for today; the office telemetry shows tokens and cost today.
- Office `ready` is true when at least one employee has a list with a usable rung that has a key, or the global model is ready.
- Schema: one additive Alembic migration `0011` (new `model_usage` table; nullable `timeout_s` on `ai_model`). Back up `data/live/aos.db` first. Keep 90 days of usage rows; prune daily.
- Decision (owner, 2026-11-28): continuous run pre-approved.

**Never:**
- No budgets or spend limits (later), no charts library, no new runtime dependency, no git commits, no key text anywhere.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Success | qa turn, primary answers, 1,200 in / 300 out tokens, price 0.5/1.5 | 1 row ok, cost 0.00105 | N/A |
| Fallback | primary 503 then backup ok | 2 rows: failed (error) then ok with fallback_from=primary | N/A |
| Timeout | primary exceeds its 60 s timeout | row `timeout`, backup tried, turn answers | N/A |
| No key | rung's provider has no key | row `no_key`, next rung | all no_key → existing message |
| No price | model without prices | cost 0, priced=false | N/A |
| Global | member with empty list | one row provider `global` | N/A |

</frozen-after-approval>

## Code Map

- `src/aos/app/ai/ladder.py` -- `ModelLadder.__call__` (~44-67): the attempt loop; add recording, per-rung timeout, `fallback_from`.
- `src/aos/app/ai/registry.py` -- `ModelEntry` prices; add `timeout_s` handling (validation 10-1800) and model form field; reuse `listed()` / prober for the health "listed" flag.
- `src/aos/domain/ai/registry.py` -- `ModelEntry`: add `timeout_s: int | None`.
- `src/aos/adapters/model/nvidia.py`, `claude.py` -- accept a per-call timeout; NVIDIA retries must fit inside it.
- `src/aos/app/team/team.py` -- `_current_job` context var (~39): expose a `current_job()` reader for job attribution.
- `src/aos/adapters/persistence/sqlite/models.py`, `ai_repository.py` (pattern), `migrations/versions/0010_ai_registry.py` (style) -- new `model_usage` table + repository (`record`, `today_by_member`, `today_by_model`, `recent`, `health`, `prune`).
- `src/aos/entrypoints/service/ai_wiring.py`, `team_wiring.py` (`LazyModel`) -- wire the recorder into ladders and the global path.
- `src/aos/entrypoints/api/ai_pages.py` -- Usage section, timeout field; `floor.py` -- `GET /api/models`; `floor_state.py` -- `usage`, new `ready` rule (`_model_ready` ~82); `static/floor.js` -- show tokens and cost today in the clock card.
- `src/aos/entrypoints/service/host.py` -- daily prune beside `_backup_if_due`.

## Tasks & Acceptance

**Execution:**
- [x] domain + migration `0011` + repository -- the ledger.
- [x] `ladder.py` + adapters -- recording, timeouts, fallback_from, global row.
- [x] `ai_pages.py`, `floor.py`, `floor_state.py`, `floor.js`, `host.py` -- page, API, office, prune.
- [x] tests -- every I/O matrix row (fake adapters and an in-memory recorder), plus a SQLite contract round-trip for `model_usage` and the prune.

**Acceptance Criteria:**
- Given the live service restarted, when each employee answers one live turn, then `model_usage` has a row per attempt with the right member, model and tokens, and `/ai` Usage shows them.
- Given `GET /api/models`, then each registry chat model shows listed/not, last outcome and failures in the last hour.
- Given the office page, then tokens and cost today are visible and `ready` is true on this install.

## Verification

**Commands:**
- `bash scripts/gate.sh` (in `D:\projects\jarvis`) -- expected: all green.
- Live: restart; CLI `say` one line to each employee; query `model_usage`; `GET /api/models`.

**Manual checks:**
- Screenshot `/ai` Usage section and the office telemetry at 1920x1080.

## Implementation Notes

- Built by the builder agent; review patches by the same agent; restart and live checks in the main session.
- Migration 0011 applied live after backup `backups/pre-0011/aos.db`.
- Live: one turn per employee recorded with member, job id, model, tokens and latency; `/ai` Usage section (today by employee/model, model health, last 20 attempts) renders; `/api/models` 200; office `ready` true with today's calls/tokens/cost.
- Gate green (~380 tests).

## Review Triage Log

Three layers (blind, edge-case, verification gap); ~45 findings, grouped:
- high: per-rung timeout was only a per-socket-read limit (streamed/trickling answers ran past it) - patched: the ladder enforces a total deadline per rung and for the global path.
- medium: Claude SDK retries disabled on every ladder call - patched (max_retries=2 within the deadline); timeout message wrong ("0 seconds" / time left) - patched.
- medium: NVIDIA 503 near the deadline recorded as timeout, losing the status - patched.
- medium: a ledger error made /ai and /api/models 500 - patched (fallback panel / 503 JSON); office usage failures were silent - patched (warning); ready check could fail the whole state - patched.
- low: global rows never priced; fallback_from bare id - patched; listing cache not cleared on key change, failed probe cached 10 min - patched; office cost/tokens formatting - patched; raw keys in the attempts table - patched.
- verification gaps (Claude timeout, URLError timeout, ladder deadline, recorder wiring with job id, local-midnight boundary, prune cutoff and once-a-day host run, health merge, populated tables) - patched with tests.
- deferred: tokens spent by failed/timed-out attempts recorded as 0; health query index and ready-check caching; endpoint-level /api/state test.
- rejected (low/rare): unknown outcome string in stored rows; default 300 s vs old 600 s (configurable); last_at not shown; _ago uses wall clock.


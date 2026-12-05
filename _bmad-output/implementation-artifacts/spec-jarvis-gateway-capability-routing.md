---
title: 'Jarvis gateway 2a: images go to a model that can see, a global default list, and a model test'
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

**Problem:** Agents get screenshots and renders as image blocks (`adapters/model/vision.py image_block`, wired as `see=` in `team_wiring.py:296`), but every model on every member's list is a text-only NVIDIA chat model, so the images are effectively ignored (PRD §2 "limited media input", §6.3, J-06). A member with an empty list falls straight to the config-file provider, and there is no owner-set global default (§6.4). There is no way to check that a model really does chat, tools or vision before relying on it (§6.2, §6.4 item 10).

**Approach:** The ladder becomes capability-aware. When a turn carries an image, rungs without vision are skipped, and the shared `task:vision` list is tried, after the member's own vision-capable rungs. A `default` list is used when a member has none, before the config-file fallback. A model test sends a tiny chat, a tiny tool call and (for vision models) a tiny image, then records what really worked. Register NVIDIA's `nvidia/nemotron-3.5-super-vl-120b-a12b` as a chat+vision model and put it on `task:vision`.

Verified 2026-12-05: that model answered an image question correctly and returned a correct tool call in the same turn (12 s) when sent `chat_template_kwargs: {"enable_thinking": false}`. With thinking on, it often spends its whole budget thinking and returns nothing. No Anthropic key is stored, so Claude cannot be the vision route today. NVIDIA is free.

## Boundaries & Constraints

**Always:**
- Light on this PC: no new threads or timers. A model test runs only when asked.
- Reuse `ai_assignment` for the new lists, with keys `default` and `task:vision` beside the member keys, so the AI Control Center list editor works for them unchanged. No new table for lists.
- An image turn with no vision-capable model anywhere still runs. The images are replaced by the text "[image not shown: no model that can see images is set up]" so the model knows, and a ledger row records the skip.
- The model test never sends owner data: a fixed tiny prompt, a fixed tool and a generated 64×64 test image.
- The NVIDIA adapter sends `chat_template_kwargs: {"enable_thinking": false}` only for models marked as needing it (a per-model flag set by the data step for the VL model), never globally.

**Never:**
- No change to members' existing lists or order. No mid-conversation switching or history/restore (gateway 2b). No paid provider.
- No local models. No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Text turn | no image blocks | Exactly as today | — |
| Image turn, member has no vision model | the manager's turn with a render | Text-only rungs skipped ("cannot see images"), and the `task:vision` VL model answers. The fallback note names it | — |
| Image turn, member's own vision rung | a member list contains a vision model | That rung is used first, then `task:vision` | — |
| No vision anywhere | `task:vision` empty or every rung failing | Images replaced by the placeholder text, so the turn runs text-only | Ledger records the skip |
| Empty member list | member has no assignments | `default` list used. If it is empty too, the config-file fallback as today | — |
| Model test | `POST /api/ai/models/test {ref}` | `{chat, tools, vision, latency_ms, checked_at}`, saved on the model and shown in the API | A provider error is reported per part. Never raises |

</frozen-after-approval>

## Code Map

- `src/aos/app/ai/ladder.py` -- `ModelLadder.__call__` (gateway 1 added skip handling via `_cooling`). Add the image check: a turn has an image when any message content list holds a block of type `image` (Anthropic format from `image_block`) or `image_url`. Merge rungs: the member's vision-capable rungs, then `registry.ladder("task:vision")`, without duplicates.
- `src/aos/app/ai/registry.py` -- `ladder(member)` reads `ai_assignment`. Add `"default"` fallback for an empty member list, and allow the `default` and `task:vision` keys in `save_employee` validation (`entrypoints/api/ai_api.py:341`) next to members.
- `src/aos/adapters/model/nvidia.py` -- the OpenAI-compatible adapter. Translate Anthropic `image` blocks to `image_url` data URIs for vision models. Pass `chat_template_kwargs` when the model's `no_thinking` flag is set.
- `src/aos/domain/ai/registry.py` `ModelEntry` -- add `no_thinking: bool = False` and `verified: dict | None` (the last model-test result). Migration `0021` adds both to `ai_model` and inserts the VL model (`nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b`, label "Nemotron 3.5 VL", capabilities chat+vision, price 0/0, `no_thinking` true) and the `task:vision` assignment, only if absent.
- `src/aos/adapters/persistence/sqlite/ai_repository.py`, `models.py` -- map the new fields.
- `src/aos/app/ai/` new `model_test.py` -- the test (chat, tool, vision parts). The API route sits beside `/api/ai/providers/{id}/test` in `ai_api.py`.
- `frontend/src/pages/ai/` -- show `default` and `task:vision` lists in the existing employee-list editor, and add a "Test" button with the result on the model row. Keep the existing design.

## Tasks & Acceptance

**Execution:**
- [x] ladder, registry and api -- image-aware rung merge, the placeholder, the `default` list and the new list keys.
- [x] nvidia adapter -- image block translation and `no_thinking`.
- [x] domain, migration `0021` and repository -- fields, the VL model and the `task:vision` row.
- [x] `model_test.py` and the API route -- the model test.
- [x] frontend AI pages -- the lists and the Test button.
- [x] tests -- one per matrix row with fake converser and registry.
- [x] Live check after review: the model test on the VL model reports chat, tools and vision OK. Re-run `eval --category image_understanding --category ugc_planning --label gateway2a` and compare with the baseline.

**Acceptance Criteria:**
- Given the manager receives an image from a tool, when she continues, then the VL model sees it (ledger row for `nemotron-3.5-super-vl`) and her text-only models are recorded as skipped for that turn.
- Given the live database, when migrated, then existing assignments are unchanged and the VL model plus `task:vision` exist once.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q` -- expected: all pass
- `.venv\Scripts\python.exe -m ruff check src tests` and `-m mypy src` -- expected: clean
- `cd frontend && npx tsc --noEmit && npx vitest run` -- expected: clean

**Manual checks:**
- Back up `data/live/aos.db` before the live migration.

- 2026-12-05 review: full pytest suite green, ruff clean, mypy clean (309 files); the builder reported tsc and vitest (223) clean. Live DB was already at 0021 when backed up (`backups/pre-0021/` is post-migration; `backups/pre-0020/` is the clean rollback). Verified: VL model added once (chat+vision, free, `no_thinking`), `task:vision` points to it, member lists unchanged. Service restarted 16:29, online.
- Live model test via `POST /api/ai/models/test`: Nemotron 3.5 VL chat, tools and vision OK in 1.9 s; Nemotron 3 Ultra chat and tools OK in 3.2 s.
- Eval `gateway2a` (image_understanding + ugc_planning): image-product-colours 241 s fail (baseline) → 111 s pass (gw1) → 25 s pass; ugc-storyboard 309 s fail → 111 s pass → 60 s pass; ugc-tool-choice pass at 13 s. The gain comes mostly from the vision-tool fix (no thinking). The direct image-block route to `task:vision` was not triggered by these cases; the live model test covers it.
- Builder notes accepted: `task:vision` only accepts vision models; after every seeing rung fails, the text-only retry uses the member's full list.

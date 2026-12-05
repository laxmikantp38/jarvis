---
title: 'Jarvis: compare configured models on the same eval cases'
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

**Problem:** PRD §8.3 and J-15 say to compare configured models on the same tasks (quality, accuracy, latency, cost, tool-calling reliability) and never to pick a model from marketing claims. The eval harness (`app/eval/runner.py`, `entrypoints/cli/evaluate.py`) runs cases with each member's normal model list, and `eval compare` diffs two saved runs. There is no way to force one model for a whole run, and no side-by-side view of several models with cost. The owner now has seven providers and needs evidence for which model suits which job.

**Approach:**
- `eval --model <ref>` runs the chosen cases with that one model forced first for every member (an in-process override for the run only; it never touches the live `/model` overrides or saved lists). The model's own failure is recorded, not hidden by fallback: with `--model`, fallback is off by default, and `--allow-fallback` turns it back on.
- `eval bench --models a,b,c [--category ...] [--only ...]` runs the same cases for each model in turn and saves one run per model (label `bench-<date>-<model>`).
- `eval compare-many <label>...` prints a table per category and overall: pass rate, average latency, tokens, estimated cost (from the model's prices; free shown as 0), tool-call success rate, and errors.
- `GET /api/eval/runs` and `GET /api/eval/compare?labels=a,b,c` expose the saved runs and the comparison as JSON, for a later AI Control Center tab (UI not part of this spec).

Owner decisions (2026-12-05): continuous run pre-approved; light on resources (models are run one after another, never in parallel).

## Boundaries & Constraints

**Always:**
- **Isolation:** the forced model applies only inside the eval process. Live overrides, lists and usage health are untouched. Eval ledger rows already use `eval:` member labels; keep that.
- **Sequential:** one model, then the next, with the existing per-case timeouts. Print progress per case (unbuffered) so the owner can watch.
- **Guards:** the existing job and approval guards stay (eval never creates jobs or approvals). The bench refuses to start when a model ref is unknown, disabled or has no chat capability, naming why.
- **Cost:** estimated from `price_in`/`price_out` per million tokens. Free (0) shows "free"; unpriced shows "unpriced".
- **Tool reliability:** the share of cases with `expected_tools` where every expected tool was called and succeeded.

**Never:**
- No change to which models members use. No parallel model calls. No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Force one model | `eval --model groq:openai/gpt-oss-120b --category simple_chat` | Every case answered by that model; the saved run records it | — |
| Model fails | the forced model errors | The case is recorded as error; no fallback unless `--allow-fallback` | — |
| Bench | `eval bench --models a,b --category reasoning` | Two saved runs, then the comparison table | — |
| Unknown model | `--model nope` | Refused before running, naming the problem | Exit 2 |
| Compare many | `eval compare-many x y z` | Per-category and overall table with cost and tool reliability | Missing label: named |
| API | `GET /api/eval/compare?labels=x,y` | The same numbers as JSON | 404 for an unknown label |
| Live untouched | bench running | Live `/model` overrides and lists unchanged | — |

</frozen-after-approval>

## Code Map

- `src/aos/entrypoints/cli/evaluate.py`: the flags and the `bench` and `compare-many` subcommands.
- `src/aos/app/eval/runner.py`: a forced-model hook, injected as a talk wrapper or ladder view for the eval team only. Look at how `route=` and `verify` were added; follow that pattern. The fallback toggle.
- `src/aos/app/eval/report.py`: `format_compare_many` and the cost and tool-reliability numbers.
- New `src/aos/entrypoints/api/eval_api.py`: the two GET routes, registered like the others.
- Do NOT edit frontend files, router.py, telegram files, project_memory.py or migrations (another builder is working there).
- Tests: one per matrix row with fake models and a temporary eval directory.

## Tasks & Acceptance

**Execution:**
- [ ] forced model and the fallback toggle.
- [ ] bench and compare-many.
- [ ] eval API.
- [ ] tests.
- [ ] Live: I (the orchestrator) run a small bench. Do not run live evals yourself.

**Acceptance Criteria:**
- Given `eval bench --models groq:openai/gpt-oss-120b,nvidia:nvidia/nemotron-3-ultra-550b-a55b --category simple_chat --category reasoning`, when it finishes, then two runs are saved and one table compares pass rate, latency, tokens, cost and tool reliability.
- Given a bench running, then no live override, list or health state has changed afterwards.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`: expected all pass
- `.venv\Scripts\python.exe -m ruff check src tests` and `-m mypy src`: expected clean
- 2026-12-05 review: full pytest green, ruff clean, mypy clean (344 files), frontend build OK. Live from the 22:25 restart; DB migrated to 0027 (backups pre-0026, pre-0027). Live APIs answer (/api/activity lists real lifecycles, /api/feedback/stats, /api/eval/runs).
- Accepted: health seeding skips eval: ledger rows, so a bench cannot cool a model for live work.

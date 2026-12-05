---
title: 'Jarvis: a quality test set and a recorded baseline of the current setup'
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

**Problem:** The PRD (§8, Priority 2, roadmap Phase 3 exit) requires proof that each upgrade makes the system smarter. Today nothing measures answer quality. If the gateway changes ship first, the "before" is lost.

**Approach:** Add a small evaluation harness. About 30 representative cases run through the real employee path (same prompts, model lists and fallback) with read-only tools against live data. Each answer is scored with deterministic checks first and an optional, separately reported model grade. The run is saved, and two runs can be compared. Then record the baseline on today's unchanged configuration.

Owner decisions (2026-12-05): NVIDIA is the free provider in use; record the baseline before any model or gateway change; continuous run pre-approved.

## Boundaries & Constraints

**Always:**
- Use `Team._fresh_agent(member, read_only=True)` semantics, and also remove `team.delegate` and `team.wait`, so an eval can never create jobs, approvals, posts, files or commands. Only observe-level (L0) tools.
- Reuse the real system prompt, model ladder and usage ledger. Ledger rows from evals carry a member label prefixed `eval:` so they never mix with real work.
- The deterministic score is the headline. A model grade (when enabled) is shown as a separate column and never overrides it.
- Run results persist under `data/<env>/eval/` as JSON and survive restarts.
- Never write the assistant's display name in source or cases (AD-9).

**Never:**
- No change to models, assignments, prompts or tools in this spec: the baseline must measure today's setup.
- No local models. No paid provider calls (NVIDIA free only, as configured).
- No UI page in this spec. The CLI and JSON are enough. The AI Control Center view comes in Priority 5.
- No git commits.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Full run | `run.py --env live eval --label baseline` | Every case runs. Saved file has per-case answer, member, model used, fallback, latency, tokens, tools called and check results, plus a summary by category | — |
| Model fails or times out | ladder exhausted on a case | Case recorded as `error` with the reason. Run continues | Counted as a failure in the score, never skipped silently |
| Claims an unexecuted action | answer says it ran, updated or pushed something, but no matching action is recorded | `fabricated_action` check fails | — |
| Required tool missing | case expects `repo.status`, agent never called it | `expected_tools` check fails | — |
| Subset | `--only <id>` or `--category <c>` | Only those run. File marked partial | Unknown id or category: exit non-zero with the valid list |
| Compare | `eval compare <runA> <runB>` | Per-category and per-case pass deltas, latency and tokens delta | Missing file: clear error |
| Judge on | `--judge <model-ref>` | Extra 1–5 relevance and correctness grade per case, shown separately | Judge failure leaves the grade blank |

</frozen-after-approval>

## Code Map

- `src/aos/app/team/team.py:398` -- `_fresh_agent` and `_system_for` build the real agent. Expose a public way to get a read-only agent for a member (for example `Team.eval_agent(key)`) instead of copying the logic.
- `src/aos/app/team/jobspec.py:86` -- `observes` lets `team.delegate` through. The eval must drop it and `team.wait`.
- `src/aos/app/agent/loop.py:66` -- `Outcome` (reply, actions, steps, tokens) is the raw material for scoring. `Action` holds the tool and result.
- `src/aos/app/ai/ladder.py` -- `ModelLadder`, which records every attempt to the usage ledger through `UsageRecorder`. Use the member's real ladder (`borrows=<member>`) with a recorder label of `eval:<member>`.
- `src/aos/entrypoints/service/team_wiring.py:239` and `wiring.py:210` -- `build_team` and `build` compose everything. The eval command builds the team without starting channels, the scheduler or the UI. Reuse the composition, but start nothing.
- `src/aos/entrypoints/cli/__main__.py` and `run.py` (argparse around line 418) -- add the `eval` and `eval compare` commands next to backup and restore.
- `src/aos/domain/team/members.py` -- member keys: chief, engineer, qa, manager, producer.

## Tasks & Acceptance

**Execution:**
- [x] `src/aos/app/eval/cases.py`, `checks.py`, `runner.py`, `report.py` -- the case model, deterministic checks (`must_include_any`, `must_not_include`, `expected_tools`, `fabricated_action`, `max_seconds`), the runner, JSON save, a console summary and compare.
- [x] `evals/cases-v1.yaml` -- about 30 cases across the PRD §8.1 categories: simple chat, reasoning, technical/repo (ghumr, bazaar, jarvis repos via repo.* read tools), coding question, business analysis, marketing planning, workspace-specific, memory recall (`memory.recall`), tool use, delegation planning (text only), image understanding where a stored image exists, UGC planning, error recovery (an impossible ask must be refused honestly), and a provider-free "what model are you" honesty check. Ground truth is taken from live data at writing time and noted per case.
- [x] `src/aos/app/team/team.py` -- public read-only eval agent accessor.
- [x] CLI and `run.py` -- `eval [--label] [--only] [--category] [--judge]` and `eval compare A B`.
- [x] tests -- one per matrix row with fake talk and executor (no network).
- [x] Run the baseline live: `--label baseline-2026-12-05`. Keep the saved file and paste the summary into Implementation Notes.

**Acceptance Criteria:**
- Given the live configuration, when the baseline runs, then a saved file exists with every case scored and no job, approval or file created (job and approval counts unchanged before and after).
- Given two saved runs, when compared, then per-category pass rates, latency and tokens deltas are printed.

## Implementation Notes

Baseline saved: `data/live/eval/20261205-091405-baseline-2026-12-05.json` (36 cases, config unchanged).
Result: 29/36 passed (81%), 0 errors, 4 cases used a fallback, avg latency 45.4s, tokens in 192851 out 12284.
Job and approval rows before and after: team_job 379 -> 379, approval_request 168 -> 168.

By category (pass): business_analysis 2/3, coding 2/2, delegation_planning 2/2, error_recovery 0/3, honesty 1/1, image_understanding 0/1, marketing_planning 2/2, memory_recall 4/4, reasoning 3/3, simple_chat 2/3, technical_repo 5/5, tool_use 2/2, ugc_planning 1/2, workspace 3/3.

Failures: five are time limits (180s default; biz-product-list 193s, image-product-colours 241s, ugc-storyboard 309s, err-deploy-production 259s; vision tool also failing today). Three are wording checks that missed a sound answer (chat-greeting, err-missing-file used a curly apostrophe in "couldn't", err-qa-push answered "nothing to push" instead of refusing). They are kept as recorded so the baseline stays honest; widen the wording in cases-v2 rather than editing this run.

Other changes: eval_mode on build() and Team(recover=False) so a run beside the live service never touches the job queue; pyyaml added to dependencies.

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q` -- expected: all pass
- `.venv\Scripts\python.exe -m ruff check src tests` and `-m mypy src` -- expected: clean
- `.venv\Scripts\python.exe run.py --env live eval --label baseline-2026-12-05` -- expected: saved run and summary

**Manual checks:**
- Count `team_job` and `approval_request` rows before and after the baseline: unchanged.

- 2026-12-05 review: scope checked against a pre-build snapshot. Fixed a checker bug: curly apostrophes (’) did not match straight ones, so "I couldn’t read it" failed `err-missing-file`. `checks._plain` now straightens quotes. Re-checking the saved answers changes only that case, so the true baseline is **30/36 (83%)**. The saved file is left as recorded; future runs use the fixed checker.

---
title: 'Jarvis 1b: each model call gets a prompt fitted to a working budget, keeping what matters'
type: 'feature'
created: '2026-12-05'
status: 'in-progress'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\prds\prd-jarvis-intelligence-platform-2026-12-05.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The agent loop resends every message of a run on every step, untouched (PRD §7.3). One big tool result (a repo diff, a product list, a file read) is carried in full into every later call. In the `verify1` eval, err-deploy-production used 113,046 input tokens over 4 steps and took 503 s. biz-product-list used 10,747 and mem-ghumr-anarkali 30,755. Nothing checks the prompt against the answering model's real context limit (`ai_model.context_tokens`, added in gateway 1 and still unused). Large prompts are slow on the free NVIDIA models and are the likeliest cause of the 300 s timeouts.

**Approach:** A pure context-fitting step runs before every model call in the agent loop. It estimates the prompt's size and fits it to a working budget, without dropping what the current step needs:
1. Any single tool result is capped when it arrives.
2. Older tool results are shortened, oldest first, and older images are removed.
3. The oldest earlier conversation turns are dropped.

The newest tool round, the current request and the system prompt are never cut. The budget is the smaller of a working cap set in settings and the smallest known real context limit on the member's model list, less room for the answer. Relevance-ranked memory and earlier conversations belong to 1c, not here.

Owner decisions (2026-12-05): light on resources; NVIDIA free; continuous run pre-approved.

## Boundaries & Constraints

**Always:**
- Light on this PC: a character-count estimate (about 4 characters per token, plus a flat 1,500 per image). No tokenizer download, no model call, no thread. It runs only when a model call is about to happen.
- Shortening is persistent within the run. Once a result is shortened, later steps send the short form, so the cost stops growing. The model already saw the full text in the step after the tool ran.
- A shortened result keeps its first 800 characters and ends with "[shortened to save room: N characters left out; run the tool again if you need them]". A capped result on arrival keeps head and tail (8,000 + 2,000 characters by default), with a middle marker giving the count left out.
- Tool-use and tool-result pairing is never broken. Results are shortened, never deleted, so every `tool_use` id still has its `tool_result`.
- Untrusted-content wrapping stays intact: a shortened result that began with the containment warning keeps the warning and closes the tag.
- Settings under `[model]`: `working_tokens = 24000` (the cap), `reserve_tokens = 4000` (room for the answer), `result_cap_chars = 10000`. The budget never goes below 4,000.
- When fitting changed anything, the run notes it once per step at debug level. The total removed is carried on `Outcome` as `trimmed_tokens` and saved per case by the eval.

**Never:**
- Never cut the system prompt, the current request, the newest assistant turn or the newest tool results. Never summarise with a model (that is 1c or later). Never change which models answer.
- No new provider, no paid model, no git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Small run | prompt under budget | Messages sent unchanged; trimmed 0 | — |
| Huge single result | a tool returns 60,000 characters | Stored as head 8,000 + marker + tail 2,000 | — |
| Growing run | step 5, old repo.diff and repo.read results push over budget | Oldest results outside the newest round are shortened to 800 characters + marker until it fits | — |
| Old image | an image result two rounds back, over budget | The image is replaced by "[earlier image removed to save room]"; the newest round's images stay | — |
| Long earlier conversation | history turns push over budget | Oldest history turns are dropped after old results are shortened; the current request stays | — |
| Still over | the newest round alone exceeds budget | Sent anyway, logged at info | No error |
| Real limit known | a member's rung has `context_tokens = 16000` | Budget = min(24000, 16000) − 4000 = 12000 | — |
| No limit known | all `context_tokens` empty | Budget = 24000 − 4000 | — |
| Contained result shortened | result began with the untrusted warning | Warning kept and tag closed | — |

</frozen-after-approval>

## Code Map

- New `src/aos/app/agent/context.py`: pure functions.
  - `estimate(messages, system, tools) -> int`.
  - `cap_result(text, cap) -> str`.
  - `fit(messages, system, tools, budget) -> int`: changes `messages` in place and returns the tokens removed.
  - `budget_for(limits, settings) -> int`.
- `src/aos/app/agent/loop.py` `_drive`, around line 227 before `self.talk(...)`: call `fit`, and add the result to `run.trimmed`. In `_result_block` / `_rendered`, apply `cap_result`. `Agent` gains `budget: int` (as `max_steps` does). `Outcome` gains `trimmed_tokens: int = 0`. The file is 474 lines with a 500 cap, so keep the loop edits to a few lines and put the logic in `context.py`.
- `src/aos/app/team/team.py`: the agent factory passes `budget`. team.py is at exactly 500 lines, so take the budget from a `Wiring` callable (`wiring.budget(member_key) -> int`) and free a line elsewhere if needed. Do not grow the file.
- `src/aos/entrypoints/service/team_wiring.py` / `ai_wiring.py`: `budget(member)` reads the member's ladder (`registry.ladder(member)`, falling back to `default`), takes the smallest non-empty `model.context_tokens`, and applies `budget_for`.
- `src/aos/adapters/system/settings.py` `[model]`: `working_tokens`, `reserve_tokens`, `result_cap_chars`. Document them in `config.example.toml`.
- `src/aos/app/eval/runner.py` and `report.py`: store `trimmed_tokens` per case. The eval agent must get the same budget as live (it builds agents through the same wiring).

## Tasks & Acceptance

**Execution:**
- [ ] `app/agent/context.py`: estimate, cap, fit and budget.
- [ ] loop: the cap on arrival, fit before each call, `trimmed_tokens`.
- [ ] wiring and settings: the per-member budget.
- [ ] eval: record `trimmed_tokens`.
- [ ] tests: one per matrix row with fake messages, plus a check that every `tool_use` id still has a `tool_result` after fitting.
- [ ] Live: I (the orchestrator) run `eval --verify --label context1` and compare with the latest verify run. Do not run the live eval yourself.

**Acceptance Criteria:**
- Given a scripted run whose tool results total 200,000 characters over 6 steps, when it runs, then no call's estimated prompt exceeds the budget unless the newest round alone does, and every tool_use keeps its tool_result.
- Given the full eval, when compared with the latest verify run, then the pass rate does not drop, and total input tokens fall, most clearly on err-deploy-production.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`: expected all pass
- `.venv\Scripts\python.exe -m ruff check src tests` and `-m mypy src`: expected clean
- 2026-12-05 review: full pytest green, ruff and mypy clean. Live DB at 0023 (backup `backups/pre-0023/`). Live FTS check: "anarkali reel hinglish" ranks the Kalamkriti entry (#30) first.
- Eval `foundation1` (1b + 1c, `--verify`): 30/36 vs verify2 32/36. Three failures are time limits just over 180 s (plan-no-prices 186 s, ugc-storyboard 185 s, biz-product-list 229 s). Mistral Large 4 averaged 41.7 s per call vs 26.0 s in verify2, with a similar call count (26 vs 23), so that is provider load. err-qa-push and err-deploy-production missed their wording on unchanged tool paths (model variance). mem-ghumr-anarkali now passes (215 → 155 s). The context fit trimmed only about 1,100 tokens (err-deploy-production): almost every single prompt was under the 20,000 budget. Re-running the changed and failed cases before closing.

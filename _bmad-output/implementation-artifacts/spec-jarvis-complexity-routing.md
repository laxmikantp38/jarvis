---
title: 'Jarvis 1f: each request is sized up first; simple ones take a fast light path, complex ones plan'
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

**Problem:** Every request takes the same path (PRD §7.1, §7.2, §6.4 "model per task category", J-10).
- A "hi" to Meera waits on Mistral Large 4, which took 26–50 s per call tonight. Simple chat and a campaign plan get the same model, the same step budget and no planning.
- Complex multi-step work starts acting without a plan.

**Approach:** Before a job runs, a light, pure classifier sizes up the request into the PRD's four levels: 1 simple, 2 contextual, 3 analytical, 4 multi-step. The level decides three things:
- **Model order.** Level 1 tries the shared `task:quick` list first (seeded with Nemotron 3 Ultra, about 6–13 s per call), then the member's own list. Levels 2–4 use the member's list as today.
- **Step budget.** Level 1 gets a small budget (4 steps). The others use `max_steps` as today.
- **Planning.** Level 4 gets one instruction to write a short plan (steps, who does each, what "done" looks like) before acting.

The level is recorded on the job and in eval results. An active `/model` override still comes first.

Owner decisions (2026-12-05): light on resources; continuous run pre-approved.

## Boundaries & Constraints

**Always:**
- **Light:** the classifier is a pure function using word lists, length and markers (questions, workspace names, verbs such as build, deploy, campaign, compare, analyse, plan, research, remember, last time). No model call, no thread.
- **Conservative:** when unsure between two levels, pick the higher one. Anything that names a tool-like action (make, publish, deploy, fix, build, create, send, delegate) is never level 1.
- **Model order:** override first (2b), then `task:quick` for level 1 only, then the member's list, without duplicates. Vision routing and the breaker apply as today.
- **Fallback:** if `task:quick` is empty or all of it is cooling, the member's list answers as today.
- **Level 1 step budget:** `[team] quick_steps = 4`. If a level-1 job reaches its budget while still calling tools, it is promoted: the rest of the run gets the normal `max_steps`, and the job note says "promoted to level 2". It never stops short.
- **Level 4 plan instruction:** one short appended paragraph. It never forces a tool call, and it does not apply to child jobs (their lead planned).
- **Record:** a job note "understood: level N (<name>)". Eval `CaseResult.level`, and the eval summary shows the pass rate per level.
- **Settings:** `[team] route_by_complexity = true`, `quick_steps = 4`. Migration `0025` seeds `task:quick` (Nemotron 3 Ultra) if absent; it only adds.
- **Seeding:** `task:quick` goes in `SHARED_LISTS` and the list editor (rendered generically), and its history is recorded like the other lists (2b).

**Never:**
- No model call to classify. No change to tools, permissions, approvals or members' saved lists. The answer check (1e) and the claim check (1d) apply as today.
- No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Greeting | "hi" / "kya scene hai?" to Meera | Level 1; Nemotron (task:quick) answers first; step budget 4 | — |
| Short question | "what is 18% of 2400?" | Level 1 | — |
| Contextual | "what did we decide about the Anarkali reel last time?" | Level 2; member list | — |
| Analytical | "compare our top 3 Bazaar products and recommend one" | Level 3 | — |
| Multi-step | "plan and launch a Diwali campaign for GHUMR" | Level 4; plan instruction added | — |
| Action word | "make a reel for this jhumki" | Never level 1 (at least 3) | — |
| Level 1 runs long | level-1 job still calling tools at step 4 | Promoted; continues with max_steps; note "promoted to level 2" | — |
| Override active | `/model meera gpt-5.5` and "hi" | The override answers first, then task:quick | — |
| task:quick empty | list emptied by owner | Member list as today | — |
| Flag off | `route_by_complexity = false` | Today's behaviour | — |
| Child job | delegated job | Classified for model order; never gets the plan instruction | — |

</frozen-after-approval>

## Code Map

- New `src/aos/domain/team/complexity.py`: the pure classifier `level_of(text) -> Level` (an IntEnum with names), with its word lists.
- `src/aos/app/team/team.py`: around the agent factory and run start (`_fresh_agent` / where the brief is built), classify the job brief, choose the ladder order and step budget, add the level-4 paragraph, and note the level. team.py is at the 500-line cap, so put the glue in a mixin (like `answer_review.py`), e.g. `app/team/routing.py`.
- `src/aos/app/ai/ladder.py` / `registry.py`: a way to ask a member's ladder to prefer `task:quick` for this call or run. For example, a per-agent `prefer` list passed to the talk function, or a `ModelLadder.with_preferred(list_key)` view. Keep the override first.
- `src/aos/app/agent/loop.py`: promotion when the quick budget is reached while tools are still being called. Keep the loop change small (the 500-line cap).
- `src/aos/domain/ai/registry.py`: `QUICK_LIST = "task:quick"` added to `SHARED_LISTS`. Migration `0025` seeds it.
- `src/aos/adapters/system/settings.py` `[team]`: the two settings. `config.example.toml` documents them.
- `src/aos/app/eval/runner.py`, `report.py`: `level` per case and the pass rate per level.

## Tasks & Acceptance

**Execution:**
- [ ] the classifier and its tests (every matrix example plus 20 more realistic owner messages in English and Hinglish).
- [ ] routing glue: model order, step budget, promotion, the plan paragraph and the job note.
- [ ] `task:quick` list, migration 0025, settings.
- [ ] eval: level per case and per-level summary.
- [ ] Live: I (the orchestrator) back up, restart and run the full eval. Do not run live evals, restart services or touch live data yourself.

**Acceptance Criteria:**
- Given "hi" to Meera, when it runs, then Nemotron 3 Ultra answers (ledger) and the reply time is well under her Mistral time.
- Given the full eval, when compared with the last full run, then the pass rate does not drop and simple_chat latency falls.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`: expected all pass
- `.venv\Scripts\python.exe -m ruff check src tests` and `-m mypy src`: expected clean
- 2026-12-05 review: full pytest green, ruff clean, mypy clean (323 files), tsc clean. Live DB migrated to 0025 at the 21:10 restart (backup `backups/pre-0025/`): `task:quick` = Nemotron 3 Ultra.
- Live check: "hi Meera, kaisi ho?" was answered by Nemotron 3 Ultra in 12 s (her previous call, on Mistral Large 4, took 29 s). The reply was in persona, with 'aap'. The full eval is still to run (deferred because of the usage limit); it will be measured with the next full run.
- Accepted builder notes: word-list heuristic (for example "kal ka plan kya hai?" comes out as level 3, the safe direction); promotion counts model calls through a `QuickStart` wrapper, so loop.py is unchanged; registry seeds were moved to `app/ai/seeds.py` to stay under the line cap.

# Testing

Three layers: the backend gate (ruff, mypy, pytest), the frontend checks (tsc, vitest), and the eval
harness, which measures answer quality against the real setup.

## Backend

```
bash scripts/gate.sh
```

The gate runs, and stops at the first failure: `ruff check .`, `ruff format --check .`, `mypy` (strict, package
`aos`) and `pytest -q`. It uses `.venv/Scripts/python.exe` (or `.venv/bin/python`). There is no PowerShell
version (`scripts/gate.ps1` does not exist).

Single steps, from the repo root:

```
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m pytest -q tests/unit/test_model_switching.py   # one file
.venv\Scripts\python.exe -m ruff check src tests
.venv\Scripts\python.exe -m mypy src
```

- Tests live in `tests/unit/` and `tests/contract/` (104 `test_*.py` files). They use fakes, with no network
  calls, no real Telegram messages and no real social posts (a dry-run publisher records what would be sent).
- Database tests migrate a throwaway file with the real Alembic migrations (`AOS_DATABASE_OVERRIDE`).
- `tests/unit/test_naming_rule.py` fails if the configured assistant name (read from `assistant-names.toml` or `ASSISTANT_NAME` in the
  environment or `.env`) appears in `src/`, `tests/`, `migrations/`, `run.py` or the frontend sources.
- Ruff also enforces the code limits: at most 5 arguments, 50 statements and 10 branches per function, type
  annotations, security rules, no stray `print` outside entrypoints.

Latest recorded results: pytest **1486 passed** (UI controls review, 2026-12-05 23:20); later reviews on
2026-12-06 (voice in app, Mona) report the full pytest run exiting 0 and ruff and mypy clean (375 files).

## Frontend

From `frontend/`:

```
npx tsc --noEmit        # type check
npx vitest run          # unit tests (also: npm test)
npm run build           # tsc --noEmit, then vite build into dist/
```

37 test files sit beside the pages and components (`*.test.ts(x)`). Latest recorded count: vitest **301
passing** (2026-12-05). `run.py` builds the interface itself at start when its sources changed.

## CI

`.github/workflows/ci.yml` runs on pushes to `main` and on pull requests: a `quality` job (pip install
`.[dev]`, ruff check, ruff format check, mypy, pytest, a naming step) and a `frontend` job (Node 22, `npm ci`,
`npm test`, `npm run build`). The naming step is broken today (see [known-issues.md](known-issues.md)).

## Eval harness

The eval runs fixed quality cases through the **real** employee path with the real model lists, and saves
the results. It builds the team the way the service does but starts no channels, scheduler or interface, and
leaves the job queue alone (`eval_mode`), so it can run beside the live service. It checks that the
`team_job` and `approval_request` row counts are the same before and after.

### Cases

`evals/cases-v1.yaml`: 36 cases in 14 categories (simple chat, reasoning, business analysis, coding,
technical repo, tool use, delegation planning, marketing planning, UGC planning, image understanding, memory
recall, workspace, error recovery, honesty). Each case names a member and a prompt. Checks are
deterministic: `must_include_any`, `must_include_all`, `must_not_include` (case-insensitive),
`expected_tools` (a name ending in `.` accepts the family), `max_seconds` (default 180), and on every case a
check that the answer claims no action that no tool call backs. `ground_truth` notes where the expected words
came from. If the setup changes on purpose, update the case and bump the file version rather than editing a
saved run.

### Commands

```
python run.py --env live eval --label <name>                 run every case, save the run
python run.py --env live eval --only <case-id> --category <c> run a subset (both repeatable)
python run.py --env live eval --verify --label <name>        put substantial answers through the answer check
python run.py --env live eval --judge <provider:model>       also grade relevance and correctness 1-5 with that model
python run.py --env live eval --model <provider:model>       force one model first for every case
         add --allow-fallback to let the member's own list answer when that model fails
python run.py --env live eval bench --models A,B[,C] [--category c]   one run per model, then a comparison table
python run.py --env live eval compare <runA> <runB>          compare two saved runs
python run.py --env live eval compare-many <run> <run> ...   compare several
```

- Runs are saved as `data/<env>/eval/<YYYYMMDD-HHMMSS>-<label>.json`. `compare` accepts a file path, a file
  name or a label (the newest run with that label).
- A bench compares pass rate, latency, tokens, cost and tool reliability.
- Eval model calls are written to the usage ledger labelled `eval:`, go through the budget gate, are
  reported separately, and never put a model into cooldown for live work.
- Results are also on the AI Control Center's **Evaluations** tab (`/api/eval/runs`).
- `eval` goes through `run.py` setup, so it applies pending migrations (this happened with 0022 on
  2026-12-05). Back up first when migrations are pending.

### Recorded results

All on the live setup, from the specs' Implementation Notes and Verification sections (2026-12-05):

| Run | Scope | Result | Notes |
|---|---|---|---|
| `baseline-2026-12-05` | all 36 | 29/36 as saved; **30/36 (83%)** with the fixed quote check | avg 45.4 s, 4 fallbacks, 0 errors. Five failures were time limits, three were word checks. |
| `gateway1` | all 36 | **33/36** | avg 43.2 s, fallbacks 4 → 2. Breaker, fallback note and free pricing. |
| `gateway2a` | image + UGC planning | all passed | image-product-colours 241 s fail → 25 s pass; ugc-storyboard 309 s → 60 s. |
| `claims1` | error recovery, tool use, technical repo (10) | **9/10** | baseline 7/10, gateway1 8/10. No fabricated-action failures. |
| `verify1` | all 36, `--verify` | 32/36 | The checker lacked the briefing; fixed. |
| `verify2` | all 36, `--verify` | 32/36 as scored, **33/36** with the word list fixed | Revisions 7/9 → 2/5. Accepted. |
| `foundation1` | all 36, `--verify` (context manager + memory retrieval) | **30/36** | Three failures were time limits just over 180 s, put down to provider load (Mistral Large 4 averaged 41.7 s a call vs 26.0 s). Re-runs of the changed and failed cases were still to be done. |

Later runs exist in `data/live/eval/` (`foundation1b`, and three single-model benches on simple chat:
Groq GPT-OSS 120B, Cloudflare GPT-OSS 120B and Nemotron 3 Ultra), but their results are not recorded in the
specs. The complexity-routing change (fast path for simple requests) was checked live only (a Hinglish
greeting answered by Nemotron 3 Ultra in 12 s instead of 29 s); its full eval is still to run.

Recurring causes of failure: the 180 s time limit on long tool-using cases when a model is slow or fails
first (Kimi K3.1 failing twice before Laguna answered cost err-deploy-production 268 s), and word lists that
miss a sound answer (widened in `cases-v1.yaml` for err-missing-file and err-deploy-production).

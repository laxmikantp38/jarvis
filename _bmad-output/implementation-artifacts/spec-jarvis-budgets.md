---
title: 'Jarvis: AI budgets — money limits per month, provider, model, employee and workspace, alerts, and a free-models-only switch'
type: 'feature'
created: '2026-12-06'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\prd-v1-validation-2026-12-06.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The organisation PRD §19.2 asks that the owner can:
- set a monthly budget, plus provider, model, employee and workspace limits;
- see usage trends and get budget alerts;
- disable paid providers;
- restrict routing to free or approved models.

"Never assume a provider is free." Today the usage ledger (`model_usage`, with `cost_usd` and `priced`) and the model prices and free flag exist, but there are no limits, no alerts and no free-only switch. Paid providers (OpenAI, OpenRouter, Moonshot) are now registered and may get credits.

**Approach:** Budgets enforced in the gateway before each model call.
- **Rules:** a `budget` table (scope: global / provider / model / member / workspace; key; monthly limit in USD; alert at a percentage, default 80), migration (next free number at build time, additive).
- **Spend:** month-to-date spend comes from `model_usage.cost_usd` grouped by scope, cached for 60 s.
- **Gate:** before calling a priced, non-free model, the ladder asks the budget gate. If any matching scope is at or over its limit, that rung is skipped with the reason "budget reached: <scope>" (a ledger row with outcome skipped), so the next rung (free models) answers. If no rung is left, raise the usual `ModelUnavailable` with that reason.
- **Free-only switch:** `[budget] free_only = false`. When true, only models priced 0 (free) are used; others are skipped as "free-only mode".
- **Unpriced models count as paid:** a model with empty prices counts as paid for the free-only switch, per "never assume free". The owner can mark it free.
- **Alerts:** crossing the alert percentage or the limit sends one owner notification per scope per month ("OpenAI is at 82% of its $10 monthly budget").
- **API and UI:** `GET/POST/DELETE /api/ai/budgets`; month-to-date spend per scope in `/api/ai/usage`; an AI Control Center "Budgets" tab to list, add and remove limits, see spend bars and toggle free-only mode, in the existing design.

Owner context: free NVIDIA, Groq and Cloudflare are used now; paid accounts have no credits yet; the PRD asks never to activate paid services without approval.

## Boundaries & Constraints

**Always:**
- Light: one cached query per minute, no thread.
- Never block free models.
- Every skip is logged in the ledger with its reason.
- The budget check also applies to eval runs, which are labelled eval: and use the same gateway, but eval spend is reported separately.

**Never:**
- No automatic purchases or plan changes. No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Under budget | OpenAI $3 of $10 | Used normally | — |
| At limit | OpenAI $10 of $10 | OpenAI rungs skipped "budget reached: provider openai"; the next free rung answers | — |
| Alert | crosses 80% | One notification this month | — |
| Free-only on | any job | Only price-0 models; others skipped "free-only mode" | Nothing free: ModelUnavailable with reason |
| Unpriced | model without prices, free-only on | Skipped (treated as paid) | — |
| Workspace limit | ghumr $5 reached | Paid rungs skipped for ghumr jobs only | — |
| UI | Budgets tab | List, add, delete, spend bars, free-only toggle | — |

</frozen-after-approval>

## Code Map

- Domain and repository for budgets plus the migration.
- `app/ai/ladder.py`: the gate before each rung, reusing the cooling and skip path.
- `app/ai/usage.py` or a new `app/ai/budget.py`: spend aggregation and alerts (notify through the existing announce/notify path).
- `entrypoints/api/ai_api.py` (watch the 500-line cap; put routes in a new `budget_api.py`).
- Frontend: `pages/ai/Budgets.tsx`, a tab in `AiControl.tsx`.
- Tests: every matrix row with a fake ledger and clock; a frontend test for the tab.

## Tasks & Acceptance

**Execution:**
- [ ] table, migration, repository; gate in the ladder; free-only; alerts; API; UI; tests.

**Acceptance Criteria:**
- Given a provider at its monthly limit, then its models are skipped and a free model answers, with the reason in the ledger.
- Given free-only on, then no paid or unpriced model is called.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`, `ruff check src tests`, `mypy src`; `cd frontend && npx tsc --noEmit && npx vitest run`: expected clean

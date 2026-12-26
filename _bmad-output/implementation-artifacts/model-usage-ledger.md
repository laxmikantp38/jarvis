# Model usage ledger

One row per delegated task. Tokens come from each agent's completion notice (total tokens, not
split input/output, so cost cannot be computed exactly: no price table is available to me;
fill the cost column from the account's usage page). Before 2026-12-13 every agent ran on the
forced model `fable` (user-level override, since removed), whatever its definition said.

| Date | Task | Agent type | Model actually used | Tokens | Tool calls | Minutes | Outcome |
|---|---|---|---|---|---|---|---|
| 2026-12-13 | Phase 0 audit: Jarvis core | Explore | fable (forced) | 122,923 | 39 | 6.6 | ok |
| 2026-12-13 | Phase 0 audit: integrations + UI | Explore | fable (forced) | 118,961 | 37 | 7.1 | ok |
| 2026-12-13 | Phase 0 audit: GHUMR store | Explore | fable (forced) | 119,987 | 32 | 5.9 | ok |
| 2026-12-13 | Checkout failure investigation | Explore | fable (forced) | 156,248 | 38 | 6.1 | ok |
| 2026-12-13 | Attribution + read-only BI API | builder | fable (forced) | 200,582 | 72 | 16.9 | ok, tests 578/578 |
| 2026-12-13 | Refund/payments/suppliers/WhatsApp investigation | Explore | fable (forced) | 152,377 | 60 | 7.9 | ok |
| 2026-12-13 | Supplier performance analysis | Explore | fable (forced) | 138,934 | 31 | 5.4 | ok |
| 2026-12-13 | Payment-safety build | builder | fable (forced) | running | | | in progress |
| 2026-12-13 | Staging DB scripts + runbook | builder | fable (forced) | running | | | in progress |
| 2026-12-13 | Secrets migration + rotation runbook | builder | fable (forced) | running | | | in progress (should get a `critical` review) |
| 2026-12-12 | Team group chat | builder | fable (forced) | 176,435 | 74 | 31.6 | ok |
| 2026-12-14 | Kabir CGO v1 (spec, domain, API client, reports, Growth tab) | builder | Sonnet 5.5 | not reported | n/a | n/a | ok, see final report |

Routing from 2026-12-13: builder = Sonnet, fixer = Haiku, critical = Opus (see memory
`model-routing-policy`). New rows record the model each agent really ran on.

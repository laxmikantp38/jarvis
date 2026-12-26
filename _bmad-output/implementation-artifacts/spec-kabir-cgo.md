---
title: 'Kabir, Chief Growth Officer (v1, ghumr.in only)'
type: 'feature'
created: '2026-12-14'
status: 'done'
context:
  - '_bmad-output/implementation-artifacts/audit-cgo-phase0.md'
  - 'd:/projects/ghumr/_bmad-output/implementation-artifacts/spec-cgo-attribution-and-bi-api.md'
---

# Kabir, Chief Growth Officer (v1)

## Intent

Business outcome: the owner gets one honest growth read of ghumr.in every morning and every
Monday (revenue without test orders, orders, checkout conversion, products, stock, margin with
its certainty), plus recommendations that each carry their evidence. Measure: a report lands on
Telegram and the Growth tab with every number traceable to a Business API field, and a gap is
named as a gap, never filled.

Kabir is a peer of the CEO (both report to the owner, neither overrides the other). He reads the
GHUMR Business API (read-only, `x-bi-key`) and never writes to GHUMR, refunds, or messages a
customer. Paid advertising is OFF by a hard switch.

## Boundaries

- GHUMR only (workspace `ghumr`). Not Bazaar, Railzy, or the personal workspace.
- Reads only `GET /api/bi/v1/{summary,orders,products,margin,health}`. Key from the OS keychain
  (service `aos`, name `bi_api_key_ghumr`), never logged or printed. No key / server answers 503
  "not configured" = a clean "data unavailable" report, not an error.
- Hosted AI only through the existing ports; the report and the advisor are plain code, no model.
- No new always-on workers: the report is one `run_if_due(now)` check in the existing tick loop.
- Spend: monthly ceiling Rs 1,000 (hard cap in code, config can only lower it). Every spend needs
  a Telegram approval through the executor's approval card (`growth.spend` is Level 2).
  `PAID_ADVERTISING_ENABLED = False`: paid advertising is refused before the card and again at
  run time, with or without an approval. There is no setting that turns it on.
- (Superseded in part by `spec-kabir-direct-and-team.md`: he can now also hand work to colleagues
  directly with `team.delegate`.) Delegation to Meera (manager) / Zoya (producer) is a proposal: stored on the recommendation,
  and a job is created only when the owner approves that recommendation on the Growth tab.

## Design

domain/growth: `figures` (Basis actual|estimated|missing, rupee parsing), `snapshot` (typed
business facts + gaps + flat evidence metrics), `recommendation` (record: evidence, expected
effect, cost, risk, status, validated so a number cannot be made up), `budget` (ceiling, ledger,
the switch).

app/growth: `collect` (Business API envelopes -> Snapshot, with gaps), `advisor` (deterministic
rules -> recommendations; says when data is missing or too thin), `report` (daily / weekly
report: structure + Telegram text), `service` (run, run_if_due, decisions, spend, delegation),
`tools` (`growth.report`, `growth.recommendations`, `growth.recommend`, `growth.spend`,
`growth.propose_delegation`).

ports: `business.py` (BusinessApi), `growth.py` (GrowthStore). adapters: `web/business_api.py`
(HTTP + fixtures), `persistence/growth_store.py` (JSON files under data/<env>/growth/ghumr).

Entry: `growth_api.py` (`/api/growth`, decisions), host tick, Reports & Analytics > Growth tab
(`frontend/src/pages/reports/Growth.tsx`), CLI `growth-report --fixtures <dir>`.

## Acceptance

1. Kabir is on the roster (name from `[growth] name`, title Chief Growth Officer), has a persona,
   a model list, only `growth.*`, memory and read tools.
2. Fixtures produce a full daily and weekly report; the real run is shown in the final report.
3. 503 / missing key / 401 / network errors give a "data unavailable: reason" report; the key is
   never in any message, log line or stored file (tested).
4. A recommendation without evidence, or with an evidence value that is not in the latest
   snapshot, is rejected (tested). Thin data (< 30 counted orders, < 10 checkouts) is stated.
5. Paid advertising refused with and without approval (tested); ceiling enforced (tested).
6. Existing backend tests and frontend tests/build stay green (roster size 6 -> 7 in one test).

## Not in v1

Meta Ads, a paid ad action of any kind, Bazaar, and a
desk in the painted office (the art has none; Kabir shows with the initials avatar).

GA4 and Search Console were added after v1 (runbook-google-reporting-access.md). Google Merchant
Center (Merchant API v1) followed: a read-only source (`[growth] merchant_account_id`) giving a
"Google Shopping" section in the weekly report (feed status counts, top issues with example offer
ids, 28-day performance when Google allows it) and proposals only. Same runbook.

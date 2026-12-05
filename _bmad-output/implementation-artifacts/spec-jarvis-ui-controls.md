---
title: 'Jarvis UI: provider health and queue on the Command Center, a model picker in chat, eval results in the AI Control Center'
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

**Problem:** PRD §19 asks for three things, per the gap audit of 2026-12-05:
- **Command Center:** show provider health and the queue. Today it shows only system health (`pages/CommandCenter.tsx`, `/api/health`).
- **Chat:** a model selector. Today the only ways to switch are `/model` and the override chips in the AI Control Center.
- **AI Control Center:** benchmarking and evaluation results. Today these exist only in the CLI and the new `GET /api/eval/runs` and `GET /api/eval/compare`.

**Approach:** Use the data and APIs that already exist; add no new backend logic beyond small read endpoints if one is missing.
1. **Command Center:**
   - a "Providers" card: each provider with its usable models, calls ok and failed in the last hour, average latency, cooling models (from the health tracker, which feeds the AI Control Center Health tab), and a key or credit problem when the last error says so;
   - a "Queue" card: running, queued, waiting on the owner, and failed today, with the newest five jobs, linking to the Activity log.
2. **Chat model picker:** a small dropdown in the chat panel header for the picked member.
   - It shows the model in use: the active override, else the first of their list.
   - Choosing another model sets a temporary override through the 2b API, for 2 hours, labelled "for 2h".
   - "Auto" clears it.
   - The chip shows when an override is active, with its expiry.
3. **AI Control Center → new "Evaluations" tab:**
   - lists saved runs (label, date, forced model, cases, pass rate);
   - choosing two to four runs shows the `compare-many` table (pass rate, latency, tokens, cost, tool reliability) per category and overall, from `/api/eval/compare`;
   - the newest run per model is highlighted.

Owner decisions (2026-12-05): continuous run pre-approved; keep the existing design language.

## Boundaries & Constraints

**Always:**
- **Data sources:** read-only use of `/api/ai` (models, health, overrides), `/api/ai/overrides`, `/api/eval/*`, `/api/activity` and the job board. If a provider-health summary endpoint is needed, add `GET /api/ai/provider-health` built from the usage ledger and the health tracker (last hour), excluding `eval:` rows.
- **Model picker:** uses the existing `POST /api/command` with `/model <member> <model ref or label> for 2h`, or the override API directly if one exists for setting. It never changes saved lists.
- **Labels:** eval run labels may contain `:` and `/`; URL-encode them.
- **Design:** the existing visual style (dark, deep blue, cards). No new heavy charts library: plain tables and small bars.
- **Refresh:** cards refresh with the page's existing refresh or event stream. No new timers faster than 15 s.

**Never:**
- No change to routing, lists or models from the Command Center. No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Healthy providers | calls ok in the last hour | Card lists providers with ok/failed counts and latency | — |
| Cooling model | Kimi cooling | Shown as "cooling until HH:MM" | — |
| No credits | last OpenAI error was insufficient quota | Shown as "no credits" | — |
| Queue | 1 running, 2 queued | Counts and newest jobs, linked to Activity | — |
| Pick model | choose Groq for Meera in chat | Override for 2h; chip shows the expiry; next reply from Groq | API error shown inline |
| Auto | choose Auto | Override cleared | — |
| Evaluations | pick 3 bench runs | Comparison table per category and overall | Missing run: message |
| No runs | eval dir empty | "No evaluation runs yet" | — |

</frozen-after-approval>

## Code Map

- `frontend/src/pages/CommandCenter.tsx` (+ new `components/ProviderHealth.tsx`, `components/QueueCard.tsx`).
- Chat panel header: `frontend/src/components/CommandBar.tsx` `PanelHeader` (CommandBar is large: put the picker in a new `components/ModelPicker.tsx`).
- `frontend/src/pages/AiControl.tsx`: new tab, and a new `pages/ai/Evaluations.tsx`.
- `frontend/src/lib/api.ts` and `types.ts`: the clients.
- Backend only if needed: `src/aos/entrypoints/api/ai_api.py` provider-health route (watch the file's line count).
- Tests: vitest for each new component (fake fetch); pytest for any new route.

## Tasks & Acceptance

**Execution:**
- [x] Providers and Queue cards.
- [x] Chat model picker.
- [x] Evaluations tab.
- [x] Tests, plus tsc, vitest, and pytest/ruff/mypy if the backend changed.

**Acceptance Criteria:**
- Given the Command Center, then provider health per provider and the queue counts are visible without opening another page.
- Given the chat with Meera, when Groq is picked, then her next reply is answered by Groq and the chip shows "until HH:MM".

## Implementation Notes

- Backend: `GET /api/ai/provider-health` (route in `ai_api.py`, logic in `src/aos/app/ai/provider_health.py`). Cooling is replayed from the ledger with the breaker settings, the same way the live tracker seeds itself, because the tracker is not on the runtime. `eval:` rows are excluded.
- `pick_model` now also matches a full ref (`groq:llama`) exactly. Before this, a ref was never found, so `/model <member> <ref>` could not tell apart the same model id on two providers.
- The chat picker sets the override through `POST /api/command` (`/model <member> <ref> for 2h`, sent on the chief thread) and clears it with `DELETE /api/ai/overrides/<member>`. It then reads `/api/ai` back: if the override is not there, it shows the assistant's reply inline.
- Evaluations compares by run file name (unique), URL-encoded, instead of by label: labels can repeat.
- The Queue card reads `/api/tasks/board?project=all`. "Failed today" counts only the 40 newest finished jobs the board returns.

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `cd frontend && npx tsc --noEmit && npx vitest run`: expected clean
- `.venv\Scripts\python.exe -m pytest -q`, `ruff check src tests`, `mypy src`: expected clean if the backend changed
- 2026-12-05 review: pytest 1486 passed, tsc and vitest (301) clean; the only ruff/mypy errors were in the in-progress voice_app. Built and live from the 23:20 restart; /api/ai/provider-health returns all 8 providers live.

---
title: 'New interface: Approvals and AI Control Center pages, then retire their old pages'
type: 'feature'
created: '2026-11-28'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
baseline_tree: 'ecda3a159865e24552aea5f1c275fbaef29bdb4e' # working-tree snapshot; diff against this
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\AUDIT-AND-PLAN.md'
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-ui-shell-command-center.md'
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-ai-control-center.md'
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-model-usage-ledger.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner wants only the new interface (`/app`, React) — no old server-rendered pages. Approving work (including L3 actions, which may only be approved on the local screen) and the AI Control Center (providers, keys, models, employee model lists, usage, health) exist only as old pages (`/agent`, `/ai`, plus the approval buttons on the old office). The assistant's display name is configuration only — never write it in source, docs, UI text or assets.

**Approach:** Build both as new-interface sections matching the owner's design boards (`_bmad-output/planning-artifacts/virtual-company/designs/`, board page 10 "AI Control Center"; approvals as the in-tray shown on the Command Center/Notifications boards), backed by JSON APIs that reuse the existing services, then delete the old `/agent` and `/ai` pages and their templates.

## Boundaries & Constraints

**Always:**
- Approvals (new section reachable from the top bar's approvals badge and the Command Center KPI): pending requests with action, target, consequences, level, time left and the job/member/project they belong to; Approve and Deny; L3 approvals are allowed here because this is the local interface (same rule as the old `/agent/decide`, via `Channel.LOCAL_UI`); live updates from the event stream; past decisions (last 50). Uses existing executor/team calls (`executor.decide`, `team.decided`).
- AI Control Center section with tabs as on the board: Providers (add, edit, test connection, store/forget key write-only, env-sourced keys shown as such), Models (add with suggestions from the last test, capabilities, prices, timeout, enable/disable, remove), Agent Models (each employee's ordered list, up to 4), Usage & Cost (today by employee/model, last 20 attempts), Health (per model). Everything the old `/ai` page can do, with the same validation and rules (they live in `AiRegistry`; reuse it, do not duplicate rules in the client).
- JSON API under `/api/ai/...` and `/api/approvals...`: GET for reads; POST/DELETE for changes guarded by the same loopback same-origin check as today (`same_origin`); keys are never returned or logged.
- After both sections are live and tested: delete `entrypoints/api/agent_pages.py`, the old `/ai` HTML handlers in `ai_pages.py` / `ai_usage_pages.py` (keep any logic the API needs by moving it, not copying), and their nav entries; requests to `/agent` and `/ai` redirect to the new sections.
- Visual: the boards' design system already in `frontend/` (glass cards, palette, Inter/Plus Jakarta Sans); responsive; real data only; empty states plain.
- Decision (owner, 2026-11-28): continuous run pre-approved; only the new interface.

**Never:**
- No fake data, no key text anywhere in responses or the client, no Marvel imagery, no hard-coded product name, no git commits, no change to the approval rules themselves.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Approve L2 | pending L2 request | approved, parked job resumes, list updates live | expired → message "expired", list refreshes |
| Approve L3 | pending L3 request from this screen | approved (local UI rule) | N/A |
| Deny | pending request | refused, job continues without it | N/A |
| Add provider | form with name/kind/URL/key | provider listed, key "stored" | validation error shown inline, nothing saved |
| Env key | NVIDIA key from env var | shows "key from environment variable NVIDIA_API_KEY"; store/forget disabled with the reason | N/A |
| Cross-site | POST from another origin | 403 | N/A |
| Old URL | GET /ai or /agent | redirect to the new sections | N/A |

</frozen-after-approval>

## Code Map

- `src/aos/entrypoints/api/agent_pages.py` (`/agent`, `/agent/decide`), `floor.py` (`/api/approve`, `/api/deny`), `floor_state._approvals` -- approval reads/decisions to reuse; delete the old page.
- `src/aos/app/ai/registry.py` (`AiRegistry`), `src/aos/app/ai/usage.py` (`UsageService`), `src/aos/entrypoints/api/ai_pages.py` (`same_origin`, form handlers), `ai_usage_pages.py` -- move request handling into JSON endpoints; delete the HTML.
- `frontend/src/app/App.tsx` routes, `Shell.tsx` nav/badge, `frontend/src/lib/api.ts` -- new sections and client calls.

## Tasks & Acceptance

**Execution:**
- [x] JSON APIs for approvals and AI control (reads + guarded changes).
- [x] React sections: Approvals, AI Control Center (5 tabs).
- [x] Remove old `/agent` and `/ai` pages; redirects.
- [x] tests: pytest for every API (incl. L3 local approval, expired, cross-site 403, no key text, env key refusal, redirects); Vitest for the forms' error display and the approvals live update.

**Acceptance Criteria:**
- Given the live service, when a real L2 approval is created by a job, then it appears in the new Approvals section live and approving it resumes the job.
- Given the AI Control Center at 1920x1080, then providers, models, agent lists, usage and health show the live registry, and editing an employee's list takes effect on the next turn.

## Verification

**Commands:**
- `bash scripts/gate.sh`; `cd frontend && npm run build && npm test` -- all green.
- Live: restart; screenshot both sections via the DevTools script; approve a real request.

## Implementation Notes

- Built and patched by the builder agent; restarts and live checks in the main session.
- Live: a real L2 approval from a chief chat job appeared with its job/member, was approved (job resumed) and another denied; action log and tool permissions served; old /agent and /ai redirect; AI Control Center renders with the env-sourced NVIDIA key shown as such.
- Security fix applied in the main session during review: the old /api/approve and /api/deny had no origin guard (cross-site L3 grant possible); now guarded and verified live (cross-site and no-origin → 403).
- Gate + 39 Vitest tests green.

## Review Triage Log

Three layers; ~40 findings. high: unguarded old approve/deny (patched). medium: lost action log + tool permissions (restored as tabs), L3 without confirm, expired still approvable, misleading empty/loading states, zone, history order/labels, usage refetch on every event, mixed ok shapes, double-firing row actions, silently cut model lists, stale useResource, provider test 500s, registry read 500s, dev-proxy origin (all patched). verification gaps: repository recent order, real job_waiting_on, floor guard tests, routed renders and links, AI tabs (tests added). Deferred: none material; root URLs follow in the next spec.


---
title: 'New interface at the root: no /app prefix; old pages moved out of the way'
type: 'feature'
created: '2026-11-28'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
baseline_tree: 'eebaa47b7af40de6c6605d0fc0215cc016e75c94' # working-tree snapshot; diff against this
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\AUDIT-AND-PLAN.md'
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-ui-shell-command-center.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner wants the new interface at plain addresses ("remove the app from url"): `/`, `/office`, `/projects`, `/team`, `/tasks`, `/content`, `/calendar`, `/dev`, `/reports`, `/ai`, `/alarms`, `/notifications`, `/settings`, `/approvals`. Today it lives under `/app/...`, and several old server-rendered pages still own root paths (e.g. `/projects`, `/tasks`, `/marketing`, `/today`, `/goals`, `/revenue`, `/schedule`, `/audit`, `/memory`, `/notifications`, `/integrations`, `/settings`, `/decisions`, `/experiments`, `/review`, `/content`, `/ask`, `/ranking`, `/office`, `/legacy/office`). The assistant's display name is configuration only — never write it in source, docs, UI text or assets.

**Approach:** Serve the single-page app from the root with a fallback for every non-API path, build it with base `/`, and move every remaining old HTML page under `/legacy/...` (unlinked, kept only until its new section replaces it in later specs), so the new routes own the plain addresses.

## Boundaries & Constraints

**Always:**
- Vite base `/`; assets under `/assets/...` (hashed, long cache); `index.html` no-store; favicon at `/favicon.svg`.
- Reserved prefixes never handled by the app fallback: `/api/`, `/assets/`, `/media/`, `/static/`, `/legacy/`, `/favicon.svg`. Every other GET path returns the app's `index.html` (the client router decides; unknown paths show its "Not found").
- Old `/app` and `/app/...` addresses redirect (301) to the same path without the prefix (e.g. `/app/ai` → `/ai`, `/app` → `/`).
- Every old HTML page still in the codebase moves under `/legacy/` (e.g. `/legacy/projects`, `/legacy/tasks`); nothing in the new app links to `/legacy`. JSON APIs keep their paths. The existing redirects for `/agent` and `/ai` (from the previous spec) now point at `/approvals` and `/ai` (the app route).
- Client router, sidebar, breadcrumbs, links and tests use plain paths; the project selector, stream client and command bar keep working.
- `run.py` build step unchanged except the base; the "interface not built yet" page now answers at `/`.
- Decision (owner, 2026-11-28): continuous run pre-approved; only the new interface.

**Never:**
- No deletion of old page code in this spec (each goes with its replacement), no change to JSON API paths, no git commits.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Root | GET / | the app | not built → "interface not built yet" |
| Deep link | GET /ai/health (refresh) | the app; client shows AI Control Center, Health tab | N/A |
| Old prefix | GET /app/approvals | 301 → /approvals | N/A |
| API | GET /api/overview | JSON, never the app | N/A |
| Asset | GET /assets/<hash>.js | the file, long cache | missing → 404, never index.html |
| Legacy | GET /legacy/goals | old page (unlinked) | N/A |
| Traversal | GET /assets/../run.py | 404 | N/A |

</frozen-after-approval>

## Code Map

- `frontend/vite.config.ts` (base), `frontend/src/app/App.tsx` (router basename), `Shell.tsx`, `sections.ts`, every hard-coded `/app` link.
- `src/aos/entrypoints/api/overview_pages.py` (`/app` serving + fallback, not-built page), `app.py` (registration order: APIs first, legacy pages under `/legacy`, app fallback last), `app.py` page handlers, `plan_pages.py`, `money_pages.py`, `judgement_pages.py`, `content_pages.py`, `marketing_pages.py`, `project_pages.py` (HTML part), `ask.py`, `office.py`, `floor.py` (legacy office) — re-prefix their HTML routes with `/legacy`.
- `src/aos/entrypoints/api/approvals_api.py` / `ai_api.py` redirects.

## Tasks & Acceptance

**Execution:**
- [x] base `/` build and client routes; root serving with reserved prefixes; `/app` redirects.
- [x] old HTML pages under `/legacy/...`; fix their internal links to stay inside `/legacy`.
- [x] tests: pytest for every I/O matrix row and that no new-app source contains `/app/`; Vitest route tests updated.

**Acceptance Criteria:**
- Given the live service restarted, then `/`, `/ai`, `/approvals` and a refreshed deep link render the new interface, `/app/ai` redirects to `/ai`, and `/api/...` still returns JSON.

## Verification

**Commands:**
- `bash scripts/gate.sh`; `cd frontend && npm run build && npm test` -- all green.
- Live: restart; DevTools screenshots of `/` and `/ai`; curl the redirects and an asset.

## Closure (2026-11-28)

- Verified live:
  - `/app/tasks` returns 301 to the plain path.
  - All new sections are served at the root.
  - Only `/legacy/office` remains; the 3D Virtual Office spec removes it.

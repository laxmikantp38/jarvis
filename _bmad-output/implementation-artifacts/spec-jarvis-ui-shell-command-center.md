---
title: 'Assistant new interface: React app shell, design system and Command Center on live data'
type: 'feature'
created: '2026-11-28'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
baseline_tree: '3fb6db045e07199e633f160cfee4a1183cf544d3' # working-tree snapshot; diff against this
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\AUDIT-AND-PLAN.md'
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-event-stream.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The assistant (repo `D:\projects\jarvis`; its display name is configuration only — never write it in source, docs, UI text or assets) has server-rendered pages that do not match the owner's design boards (`_bmad-output/planning-artifacts/virtual-company/designs/`, especially `03_Detailed_Page_Designs.png` page 1 and the design system strip) and cannot grow into the 13-section product.

**Approach:** Start the new interface as a React + TypeScript + Vite + Tailwind single-page app in `frontend/`, built to static files served by the existing FastAPI, with the boards' shell (collapsible sidebar with the 13 sections, top bar, persistent command bar) and the Command Center as its first real page, fed by one overview API and the live event stream.

## Boundaries & Constraints

**Always:**
- Owner decisions (fixed): React + TS + Vite + Tailwind, built to static files served by FastAPI (no Next.js, no extra always-on process); Node is needed only to build.
- Served at `/app` with SPA fallback (any `/app/...` path returns the app); the old pages keep working at their paths until each has a replacement. The office link in the old nav gains an "Open new interface" entry.
- `run.py` setup builds the app when Node is present and the `frontend/` sources changed (content hash marker like the dependency marker); without Node it serves the last build, and if none exists `/app` shows a short "interface not built yet" page.
- Design system from the boards: navy #071321 / #102D49, cyan #00BFFF, purple #895CFF for creative work, success #20D98A, warning #FFB547, danger #FF4D5E, text #F5F8FC / #94A8BA; Inter and Plus Jakarta Sans (Google Fonts, system fallback); glass cards with lit gradient edges; responsive (desktop first, usable at 1280, tablet and phone width with a collapsed sidebar).
- Shell: sidebar with the 13 sections in the boards' order (Command Center, Virtual Office, Projects, Team Management, Task Manager, Content Studio, Marketing Calendar, Development Center, Reports & Analytics, AI Control Center, Alarms & Scheduler, Notifications, Settings), app name from config at the top, system health at the bottom; top bar with breadcrumbs, project selector (All Projects / GHUMR / GHUMR Bazaar, remembered per browser), approvals count, connection status (live stream connected or not), owner label. Sections not built yet open a page that says what is coming and links to the existing old page where one exists — never fake content.
- Command bar on every page: text input plus push-to-talk using the browser's speech recognition (en-IN, with hi-IN selectable), quick chips (Status, Create Task, Today's Report, Set Alarm), sends to the chief via the existing `/api/talk`, shows the conversation in a slide-over and updates live from the event stream.
- Command Center (board page 1) with real data only: greeting with the configured name and online status, local time, KPI row (active tasks, in progress, completed today, pending approvals, employees online), GHUMR and GHUMR Bazaar project cards (open/in-progress/completed counts, recent activity, link to the workspace), team status cards (the roster's members with live state and current job), recent completed work, live activity feed (events), today's AI usage and cost, upcoming scheduled triggers, machine health. Empty states say so plainly; no sample numbers from the boards.
- The centre emblem is an original holographic core (not the Iron Man helmet). Employee names come from the roster.
- One aggregate endpoint `GET /api/overview` (+ existing `/api/state`, `/api/events`, `/api/events/stream`, `/api/projects`); the page refreshes from stream events with a 30 s fallback poll.
- Decision (owner, 2026-11-28): continuous run pre-approved.

**Never:**
- No sample/fabricated metrics, no Marvel imagery, no hard-coded product name, no git commits, no new Python runtime dependency, no auth system (loopback only).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Live update | a job completes | Command Center counts and feed update within 2 s, no reload | stream down → 30 s poll, status shows disconnected |
| Project filter | selector = GHUMR Bazaar | KPIs, feed and team cards filtered to bazaar jobs/events | N/A |
| Command | owner types "Status" and sends | message appears, chief's reply appears when the job finishes | API error → inline error with retry |
| Voice | push-to-talk in Edge/Chrome | transcript fills the input, sends on final result | unsupported browser → button disabled with a tooltip |
| Not built | click Content Studio | "coming next" page with a link to the old /marketing page | N/A |
| No build | Node missing and no build | /app shows "interface not built yet" | N/A |

</frozen-after-approval>

## Code Map

- `frontend/` (new): Vite + React + TS + Tailwind; `src/app` (shell, routing), `src/pages/CommandCenter`, `src/components` (cards, KPI, badges, progress, feed), `src/lib/api.ts` (fetch + EventSource with Last-Event-ID/after reconnect), `src/theme` (tokens).
- `run.py` -- `ensure_dependencies` pattern (hash marker) → add `ensure_frontend` (npm ci + npm run build when Node exists).
- `src/aos/entrypoints/api/app.py` -- mount `/app` (static + SPA fallback); new `overview_pages.py` for `GET /api/overview`, reusing `floor_state.py` helpers (`_members`, `_jobs`, `_usage`, `_machine`), `runtime.triggers`, `runtime.team`, the event bus, `runtime.projects`.
- `src/aos/entrypoints/api/render.py` -- old nav: add "Open new interface" link.
- Name: `settings.agent_name` served in `/api/overview` (never in frontend source).

## Tasks & Acceptance

**Execution:**
- [x] `frontend/` scaffold, theme tokens, shell, command bar, Command Center.
- [x] `/api/overview` + `/app` serving + run.py build step.
- [x] tests: pytest for `/api/overview` (shape, project filter, empty states) and `/app` fallback/not-built; a small Vitest suite for the API client's reconnect and the project filter.

**Acceptance Criteria:**
- Given the live service restarted after a build, when `/app` opens at 1920x1080, then the shell and Command Center render in the boards' style with live numbers matching `/api/state`, and a job run from the command bar updates the page without reload.
- Given 1280-wide and phone-width screenshots, then nothing overflows and the sidebar collapses on phone.

## Verification

**Commands:**
- `bash scripts/gate.sh` and `cd frontend && npm run build && npm test` -- expected: all green.
- Live: restart; screenshot `/app` at 1920x1080, 1280x800 and 420 wide; send "Status" from the command bar.

## Implementation Notes

- Built and patched by the builder agent; restarts, DevTools screenshots and live checks in the main session.
- Owner renegotiated mid-review (2026-11-28): "only new things" — `/` now redirects to `/app`, no new screen links to an old page, old office moved to an unlinked path; old page code is deleted per section as replacements land.
- Live: `/` → 302 `/app`; Command Center renders live data (KPIs, GHUMR/Bazaar cards, team, feed, usage) at 1920x1080. Headless Edge's plain `--screenshot` captures before data loads; use the DevTools script (`scratchpad/cdp/shot.mjs`) with a wait.
- Gate + 20 Vitest tests green; frontend job added to CI.

## Review Triage Log

Three layers; ~45 findings: load ordering/stale errors/missed window, hand-copied event types, id reset, debounce starvation, sticky error boundary, breadcrumb vs route, command-bar pending/voice/error visibility and heavy /api/state reads, project cards/zone/duplicate feed lines, project filter consistency, KPI meanings, failing-section 500s, owner name setting, run.py build robustness, fixture name leak + naming rule scope, accessibility, CI for frontend tests, fixture/shape contract - all patched. Rejected: none material. Deferred: closed-drawer tab order (`inert`), a dedicated /api/talk test.


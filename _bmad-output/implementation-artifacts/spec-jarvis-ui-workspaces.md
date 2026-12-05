---
title: 'New interface: workspace selector, workspace pages, Business Social Media, Personal Creator Studio, unified calendar'
type: 'feature'
created: '2026-11-28'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
baseline_tree: 'd31d5ba3c99867def45c450d6dc65cec16829b68' # working-tree snapshot; diff against this
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\ADDENDUM-WORKSPACES-IMPACT.md'
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-four-workspaces.md'
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-ui-root-urls.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner's addendum asks for the four workspaces (GHUMR, GHUMR Bazaar, Railzy, Explore The Unmapped) to be managed centrally in the new interface, with business social media and personal vlogging as separate modules and a unified calendar. The backend (previous spec) has the workspaces, divisions, social account registry and publish guard; the interface does not show them. The old `/legacy/projects`, `/legacy/marketing`, `/legacy/content` and `/legacy/today` pages still hold project, marketing and reel views. The assistant's display name is configuration only — never write it in source, docs, UI text or assets.

**Approach:** Add the workspace selector and the addendum's navigation to the new interface, a page per workspace, the Business Social Media and Personal Creator Studio modules, and a unified calendar with workspace filters — real data only — then delete the old pages they replace.

## Boundaries & Constraints

**Always:**
- Top-bar selector: All Workspaces, GHUMR, GHUMR Bazaar, Railzy, Explore The Unmapped (from `/api/projects`, remembered per browser); every list, KPI, feed, calendar and report on every page follows it.
- Navigation adds (keeping the 13 sections): Workspace Overview (`/workspaces`), GHUMR (`/w/ghumr`), GHUMR Bazaar (`/w/bazaar`), Railzy (`/w/railzy`), Explore The Unmapped (`/w/etu`), Business Social Media (`/social`), Personal Creator Studio (`/creator`). Projects (`/projects`) lists all projects including non-workspace ones.
- Workspace page tabs: Overview (site, repo, summary, division, health of the site via HTTP status and response time, open/in-progress/completed work), Activity (events for the workspace), Tasks (its jobs with controls), Files & assets (its marketing/creative assets), Memory (add/pin/delete — replaces the old workspace page), Analytics (real numbers only: jobs, usage, publishing results; connected-platform stats only when connected, otherwise "not connected"), Settings (workspace fields and social accounts: platform, handle, URL, connected status; credential set/forget write-only, same guard as AI keys).
- Business Social Media (`/social`): business workspaces only — accounts per workspace, planned/created/approved/published posts and campaigns (marketing plans and assets), UGC videos, captions; publish buttons go through the guard and approvals; never lists Explore The Unmapped.
- Personal Creator Studio (`/creator`): Explore The Unmapped only — reel calendar, footage reserve, content pipeline (items, copy, performance), vlog ideas/tasks for Zoya, titles/descriptions/SEO tags, thumbnails, Shorts/Reels; channel analytics only when connected; never lists business accounts. Replaces the old reel/footage/content pages.
- Unified calendar (`/calendar`, the Marketing Calendar section): month/week/day; shows business campaigns/posts (plan items), vlog schedules/reels, development deadlines (job deadlines), scheduled triggers; each item coloured by workspace; workspace filter; records stay in their own tables (read-only aggregation API).
- APIs: `/api/workspaces` (overview incl. site health), `/api/workspaces/{key}` (+ tabs), `/api/social` (business only), `/api/creator` (etu only), `/api/calendar?from=&to=&workspace=` — reads; changes reuse guarded endpoints.
- Another builder is adding other sections in parallel: before editing `frontend/src/app/App.tsx`, `sections.ts` or `Shell.tsx`, re-read the file and change only your own entries.
- After the new pages are verified: delete the old HTML pages they replace (`/legacy/projects`, `/legacy/marketing`, `/legacy/content`, `/legacy/today`, `/legacy/ranking`) and their handlers/templates; their data APIs stay.
- Design: the boards' design system already in `frontend/`; responsive; empty states plain; no sample numbers.
- Decision (owner, 2026-11-28): continuous run pre-approved; only the new interface.

**Never:**
- No fabricated metrics or posts, no real publishing in tests, no mixing of business and personal items in the two modules, no hard-coded product name, no git commits.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Switch | selector → Railzy | Command Center, tasks, calendar show only railzy items | N/A |
| Social | open /social | GHUMR/Bazaar/Railzy accounts + posts only | etu never appears |
| Creator | open /creator | Explore The Unmapped reels/footage/accounts only | business never appears |
| Not connected | GHUMR YouTube without token | "not connected" with how to connect | no numbers invented |
| Site health | railzy.in down | Overview shows the HTTP error and time | N/A |
| Calendar filter | workspace=etu, this month | only vlog/reel items | N/A |
| Old page | GET /legacy/marketing after delete | app Not found (404 page) | N/A |

</frozen-after-approval>

## Code Map

- `frontend/src/app/sections.ts`, `Shell.tsx` (selector), `App.tsx` routes; new pages under `frontend/src/pages/`.
- Backend: `project_pages.py` (workspace API from spec 6 + four-workspaces data), `marketing_pages.py` / `studio.py` (plans, assets), `content_pages.py` + content/footage repositories (reels), `runtime.triggers`, job repository `for_project`/deadlines; new `workspace_api.py`, `calendar_api.py`.
- Delete after verification: `plan_pages.py` (today/ranking HTML), `marketing_pages.py` HTML, `content_pages.py` HTML, `project_pages.py` HTML part.

## Tasks & Acceptance

**Execution:**
- [x] APIs (workspaces + health, social, creator, calendar).
- [x] Frontend: selector, nav, workspace pages (7 tabs), /social, /creator, /calendar, /projects.
- [x] delete replaced old pages.
- [x] tests: pytest per API and I/O row (separation in both modules, calendar filter, health error, not connected); Vitest for selector filtering, module separation and calendar filter.

**Acceptance Criteria:**
- Given the live service, then each workspace page shows its real data, /social never shows Explore The Unmapped, /creator never shows business data, and the calendar filter works per workspace.

## Verification

**Commands:**
- `bash scripts/gate.sh`; `cd frontend && npm run build && npm test` -- all green.
- Live: restart; DevTools screenshots of /workspaces, /w/etu, /social, /creator, /calendar at 1920x1080.

## Implementation Notes

- Built `workspace_api.py`, `social_api.py`, `creator_api.py` and `calendar_api.py`. On the frontend: the selector, the sidebar from `/api/projects`, Workspace Overview, `/w/:key` with 7 tabs, `/social`, `/creator`, `/calendar` and `/projects`.
- Shared helpers now exist in one copy each:
  - `lib/workspaces.ts`: the single colour map, `verbsFor` and `changeCue`.
  - `components/Tabs.tsx`.
  - `lib/zone.ts` (`useZone`).
- Old project, marketing, content, today and ranking pages are deleted; their data APIs remain.
- Verified live 2026-11-28 at 21:33:
  - All APIs return 200.
  - `/social` lists GHUMR, Bazaar and Railzy only.
  - Screenshots at 1920x1080 show live data.
  - Gate is green and Vitest passes (117).

## Review Triage Log

- Patched:
  - Duplicate colour maps, verbs, tabs and zones.
  - Hard-coded sidebar.
  - Workspace state that carried over between workspaces.
  - Reject confirmation; partial posts blocked from re-publishing (UI and `floor.py`).
  - `probe_site` ValueError; analytics int guard; credential reconnect errors.
  - Calendar one-sided range now returns 400, and a `truncated` flag is added.
  - Key collisions; refetching on every event.
- Deferred: calendar scans by date range in the repositories (a flag is shown instead).

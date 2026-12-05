---
title: 'Assistant project workspaces for GHUMR and GHUMR Bazaar with separate project memory'
type: 'feature'
created: '2026-11-28'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
baseline_tree: 'a9b0429f26b53600470a3ebee01f299b1ba4ace2' # working-tree snapshot; diff against this
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\AUDIT-AND-PLAN.md'
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-durable-task-engine.md'
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-event-stream.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** In the assistant (repo `D:\projects\jarvis`; its display name is configuration only — never write it in source, docs or UI text), GHUMR is a bare row in the owner's project list, GHUMR Bazaar is not a project at all, and nothing the team learns about either business is remembered across jobs. The owner requires the two businesses to stay completely separate.

**Approach:** Make GHUMR and GHUMR Bazaar first-class project workspaces linking their site, repository and marketing brand, give each its own project memory that agents can write and recall, and show each workspace on a page and through a JSON API. More projects can be added the same way.

## Boundaries & Constraints

**Always:**
- Project gains workspace fields: `site` (URL), `repo` (key in `[access.repos]`), `brand` (key in `[[marketing.brands]]`), `summary`. Seed (idempotent, without overwriting owner edits): `ghumr` → https://ghumr.in, repo `ghumr`, brand `ghumr`; new `bazaar` "GHUMR Bazaar" → https://bazaar.ghumr.in, repo `bazaar`, brand `bazaar`. Other existing projects keep working unchanged.
- Project memory: entries with project key, kind (`fact`, `decision`, `note`), text (max 1,000 chars), source (member key or `owner`), created at, pinned flag. Stored in its own table.
- Agent tools: `memory.remember` (inputs: project, text, optional kind) at L1 and `memory.recall` (inputs: project, optional query) at L0, returning up to 20 entries (pinned first, then newest; a query filters by words, case-insensitive). Every employee holds both.
- Separation rule: a job that has a project may only recall and remember for that project; a job without a project may use any project (the chief plans across both). A refused cross-project call says which project the job belongs to. GHUMR entries never appear in Bazaar results and vice versa.
- A job with a project gets that project's pinned entries plus the 10 newest (at most 1,500 characters together) and the workspace fields added to its brief as context.
- Workspace view: `GET /api/projects` and `GET /api/projects/{key}` return the workspace fields, open and recent jobs for that project, the latest 30 events for it, its marketing assets (by brand) and its memory. `/projects` lists workspaces with counts; `/projects/{key}` shows one, with forms to add, pin/unpin and delete memory entries (same-origin guard as `/ai`).
- Memory changes emit events on the event bus (`project.memory_added`, `project.memory_removed`) with the project set.
- Schema: one additive Alembic migration `0014` (workspace columns on `project`, new `project_memory` table). Back up `data/live/aos.db` first.
- Decision (owner, 2026-11-28): continuous run pre-approved.

**Never:**
- No embeddings or vector store yet (keyword match only), no React page (Phase 4), no git commits, no change to the separate owner task list beyond reading project keys.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Remember | GHUMR job: remember "Varanasi collection launches Dec 5" | entry saved under ghumr, source = member | N/A |
| Recall scoped | Bazaar job recalls with query "Varanasi" | no GHUMR entries returned | N/A |
| Cross-project | GHUMR job calls remember for bazaar | refused, names the job's project | N/A |
| Unscoped | chief job (no project) recalls bazaar | Bazaar entries returned | N/A |
| Context | new GHUMR job | brief carries GHUMR workspace + pinned + newest entries, ≤1,500 chars | N/A |
| Too long | text over 1,000 chars | refused with the limit | N/A |
| Unknown project | recall for "railz" | refused with known project keys | N/A |

</frozen-after-approval>

## Code Map

- `src/aos/domain/work/project.py` (`Project` ~22), `src/aos/app/work/projects.py` (`default_projects` ~11) -- workspace fields and seed.
- `src/aos/adapters/persistence/sqlite/work_repository.py`, `models.py` -- project columns and the memory repository; `migrations/versions/0013_event_log.py` (style).
- `src/aos/app/execution/catalogue.py`, `src/aos/domain/team/members.py` -- register the two tools and give them to every member.
- `src/aos/app/team/team.py` `_framed` -- add project context; the job's project comes from the durable job fields.
- `src/aos/app/events/bus.py` -- emit memory events.
- `src/aos/entrypoints/api/app.py` (`/projects` ~76) -- replace with the workspace list; new `project_pages.py` for `/projects/{key}` and the JSON API; reuse `same_origin` from `ai_pages.py`.

## Tasks & Acceptance

**Execution:**
- [x] domain + migration 0014 + repositories -- workspaces and memory.
- [x] tools + scope rule + brief context -- agent use.
- [x] pages + API + events -- owner view.
- [x] tests -- every I/O matrix row, plus a SQLite contract round-trip for memory and the project columns.

**Acceptance Criteria:**
- Given the live service restarted, then `/projects` lists GHUMR and GHUMR Bazaar with site, repo and brand, and `/api/projects/bazaar` returns its jobs and events.
- Given a live `@meera` job with project ghumr asked to remember a fact, then the entry appears on `/projects/ghumr` and not on `/projects/bazaar`.

## Verification

**Commands:**
- `bash scripts/gate.sh` (in `D:\projects\jarvis`) -- expected: all green.
- Live: restart; remember and recall per project through a real job; check both workspace pages.

## Implementation Notes

- Built and patched by the builder agent; migration 0014 applied live (backup `backups/pre-0014/`); restarts and live checks in the main session.
- Live: /projects lists GHUMR and GHUMR Bazaar with site/repo/brand; a GHUMR-scoped manager job remembered a fact that appears only under GHUMR; after patches a scoped recall returned it with source and date. Gate green.

## Review Triage Log

Three layers; ~30 findings:
- high: a project job could delegate a child to another project (cross-project memory) - patched (children inherit, cross-project refused).
- medium: agent memory injected into briefs as trusted text - patched (fenced as data, source per line); deleted text kept in events - patched (excerpt only); remember not idempotent (re-remember refused forever) - patched; unlimited duplicates - patched (dedupe + cap); out-of-job writes recorded as owner - patched; hard-coded project list for jobs - patched; jobs found by a 300-row window - patched (SQL); unpaged memory - patched.
- low: pin had no event; races on pin/remove; count not normalised; context loop break; list links; catalogue naming businesses - patched.
- verification gaps: real scope closure, real context wiring, SUPERSEDED upgrade - tests added.
- deferred: scoping repo/files/marketing tools per project; editing workspace fields/memory in the UI and config key checks; whole-word search and a 0014 migration test.


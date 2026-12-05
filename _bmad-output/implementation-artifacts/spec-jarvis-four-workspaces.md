---
title: 'Four isolated workspaces (GHUMR, GHUMR Bazaar, Railzy, Explore The Unmapped), business vs personal divisions, social account registry, workspace-aware commands'
type: 'feature'
created: '2026-11-28'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
baseline_tree: '318776baa9d032c043cc28abd9270a2b7608e432' # working-tree snapshot; diff against this
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\ADDENDUM-WORKSPACES-IMPACT.md'
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-project-workspaces.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner's addendum requires four independent workspaces managed centrally — GHUMR, GHUMR Bazaar, Railzy and Explore The Unmapped (personal vlogging) — with business and personal social media strictly separate. Today only GHUMR and Bazaar are workspaces, there is no social account registry or destination check, the team's fourth employee is a business UGC creator, and commands do not infer the workspace. The assistant's display name is configuration only — never write it in source, docs, UI text or assets.

**Approach:** Extend the existing project workspaces (spec 6) with Railzy and Explore The Unmapped, a business/personal division, a per-workspace social account registry with a publish-destination guard, re-scoped employee roles, and workspace inference (with a clarifying question when ambiguous) for chat, voice and Telegram. Backend only; the interface follows in its own spec.

## Boundaries & Constraints

**Always:**
- Workspaces: `ghumr` (business, https://ghumr.in, repo ghumr, brand ghumr), `bazaar` (business, https://bazaar.ghumr.in, repo bazaar, brand bazaar), `railzy` (business, https://railzy.in, repo railzy, summary "decision assistant for Indian train travel" from its README), `etu` "Explore The Unmapped" (personal). The existing `content` project ("Explore The Unmapped", its reel/footage/content tables and jobs) is migrated to `etu` (rename key, keep every row; old key resolves as an alias). Other projects stay as they are, not workspaces.
- `division` on workspaces: `business` or `personal`.
- Social account registry (new table): workspace, platform (youtube, facebook, instagram), handle, URL, connected flag, credential key name (keychain; never stored in DB). Seed: GHUMR — youtube @Ghumr https://www.youtube.com/@Ghumr, facebook https://www.facebook.com/ghumr.in, instagram https://www.instagram.com/ghumr.in/; Explore The Unmapped — youtube @ExploreTheUnmapped https://www.youtube.com/@ExploreTheUnmapped, facebook https://www.facebook.com/profile.php?id=100088301251160, instagram https://www.instagram.com/explore_the_unmapped/. All `connected=false` until tokens are stored. Credential key names are per workspace+platform, so a business key can never resolve for a personal account.
- Publish guard (every `marketing.publish` and any future publish): refuse unless the destination account belongs to the job's workspace and the workspace's division matches the publishing employee's division; refuse cross-workspace and cross-division; refuse when the account is not connected. Every refusal is logged as an action with the reason. No automatic cross-publishing.
- Team (owner decision): engineer "Software Developer" — ghumr, bazaar, railzy; qa "QA Tester" — ghumr, bazaar, railzy; manager "Business Social Media Manager" — business division (ghumr, bazaar, railzy), also makes business UGC/product videos (gains `marketing.make_video`); producer Zoya becomes "Personal Creator / Vlogging Manager" — `etu` only (vlog planning, review, titles/descriptions/SEO tags, thumbnails, Shorts/Reels ideas, schedules, channel analytics; holds the content/reel tools and memory for etu, no business marketing tools); chief coordinates all. Each member carries the workspaces it may work in; assigning a job outside them is refused with the reason. Personal-workspace memory and assets are not readable by business members unless the owner authorises a job explicitly.
- Workspace inference: chat, voice and Telegram text naming a workspace ("GHUMR", "Bazaar", "Railzy", "Explore The Unmapped", "my vlog/channel") sets the job's workspace; text that fits more than one, or a workspace-specific action with none named, gets a one-line clarifying question instead of running; "all"/"overall" requests run for all workspaces read-only. Replies and Telegram notifications for a workspace job are prefixed with its name ("GHUMR: ...").
- Schema: one additive Alembic migration `0015` (division column, social account table, key rename of `content`→`etu` across rows that store a project key). Back up `data/live/aos.db` first. No row deleted.
- Tests never publish to real accounts: a dry-run publisher records what would be sent.
- Decision (owner, 2026-11-28): continuous run pre-approved; Zoya becomes the Personal Creator.

**Never:**
- No real social posts in tests, no fabricated analytics, no credential in DB/logs, no git commits, no UI work here (next spec).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Business→personal | manager job (ghumr) publishes to etu instagram | refused, logged, nothing sent | reason names both workspaces/divisions |
| Personal→business | producer job (etu) publishes to GHUMR youtube | refused, logged | same |
| Not connected | publish to GHUMR youtube with no token | refused "not connected" | N/A |
| Infer | "Check Railzy for website errors" | job for engineer/qa with workspace railzy | N/A |
| Ambiguous | "Create an Instagram campaign" | asks "Which workspace — GHUMR, GHUMR Bazaar or Railzy?" | no job created |
| Personal | "Suggest five Shorts from my latest vlog" | producer job, workspace etu | N/A |
| Wrong member | assign railzy work to producer | refused with reason | N/A |
| Label | Telegram notification for a bazaar job | starts "GHUMR Bazaar:" | N/A |
| Migration | existing `content` rows | now `etu`, counts unchanged | old key still resolves |

</frozen-after-approval>

## Code Map

- `src/aos/domain/work/project.py`, `src/aos/app/work/projects.py` (seed/SUPERSEDED), `work_repository.py`, `models.py`, migrations (0014 style) -- workspaces, division, alias, social accounts.
- `src/aos/domain/team/members.py` -- roles, workspaces per member, briefs; `src/aos/app/team/team.py` `assign` scope checks; `memory_tools.py` division read rule.
- `src/aos/app/marketing/tools.py` / `studio.py` publish path; `adapters/social/*` -- destination guard, dry-run publisher for tests.
- `src/aos/app/intake/router.py` -- workspace inference and clarifying question; `src/aos/entrypoints/service/wiring.py` `_notify` / Telegram send -- workspace prefix.
- Content/reel tables keyed by project (`content_*`, footage) -- follow the key rename.

## Tasks & Acceptance

**Execution:**
- [x] data + migration 0015 + seed + alias.
- [x] social account registry + publish guard + dry-run publisher.
- [x] roles/scopes + memory division rule.
- [x] inference + clarifying question + workspace prefix on replies/notifications.
- [x] tests -- every I/O matrix row and the addendum's backend checks (1, 3-11, 13-14).

**Acceptance Criteria:**
- Given the live service restarted, then `/api/projects` lists exactly the four workspaces with their divisions and social accounts, prior content/reel data appears under Explore The Unmapped, and job/approval/usage history is intact.
- Given live chat commands "Check Railzy for website errors", "Create an Instagram campaign" and "Suggest five YouTube Shorts from my latest vlog", then they route to railzy, ask for the workspace, and route to etu/Zoya respectively.

## Verification

**Commands:**
- `bash scripts/gate.sh` -- all green.
- Live: restart; the three commands above via `python -m aos.entrypoints.cli say`; `/api/projects`; DB counts before/after migration.

## Implementation Notes

- Built and patched by the builder agent; migration 0015 applied live (backup `data/backups-pre-0015/`); restarts and live checks in the main session.
- Live: four workspaces with divisions; GHUMR + Explore The Unmapped accounts seeded (not connected); counts intact (79 jobs, 11 approvals, 125 usage rows, 5 reels); "Check Railzy..." → Railzy; "Create an Instagram campaign" → asks; "...my latest vlog" → etu/Zoya; "update on Bazaar" → Bazaar summary; Zoya's file reads outside her folders refused (stage `division`, logged).
- Main session fix: `@member` with a single workspace uses it instead of asking (router `_sole_workspace`).
- Owner change during this spec: the NVIDIA key moved from an env var to the keychain so it is managed from the UI.
- Known: an agent refused by the file guard retries until its step limit (wasteful) - deferred.

## Review Triage Log

Three layers; ~45 findings. high: cross-workspace publish by naming a workspace (patched); brand vs workspace keys / Bazaar publishing refused (patched); file access not split by division (found live, patched). medium: unscoped work bypassing division, chats spanning workspaces, stranded old producer jobs (failed with "reassigned: roles changed"), UI Post always refused, overall read-only only in the prompt (now tool-enforced), keyword misrouting, no follow-up after "Which workspace?", www/https detection, autopilot abort on one brand, migration rename gaps/merge/downgrade, unknown division crash, dotted app routes and assets traversal (all patched). Deferred: owner authorisation for business members to read personal memory; publishing for Explore The Unmapped (needs a brand/publisher and connected accounts); guard runs after the approval tap; duplicate refusal log lines; agents retrying refused file reads.


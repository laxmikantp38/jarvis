---
title: 'Jarvis: team becomes Jarvis + four employees (Developer, QA, Social Media Manager, UGC Video Creator)'
type: 'feature'
created: '2026-11-28'
status: 'done'
route: 'oneshot'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\AUDIT-AND-PLAN.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Jarvis (repo `D:\projects\jarvis`) runs 8 members (chief, manager, designer, producer, social, engineer, operator, analyst) and has no QA employee. The owner decided on Jarvis + exactly four employees.

**Approach:** Reshape `roster()` to chief (Jarvis) + `engineer` Dev Malhotra "Software Developer" + new `qa` **Ananya Iyer** "QA Tester" (a woman) + `manager` Meera Kapoor "Social Media Manager" + `producer` Zoya Mirza "UGC Video Creator". Keep existing keys. Designer, social and analyst tools move to `manager` (she makes images, writes captions, publishes, researches, and delegates video to `producer`); operator's `files.`, `system.`, `shell.run` move to `chief`. QA holds read tools plus `repo.status`, `repo.read`, `repo.search`, `repo.diff`, `repo.run` only (never writes, commits, pushes or deploys); her brief is to verify the developer's changes independently by running the repo's checks and reporting pass/fail with evidence. Update every caller that names removed members (chief and manager briefs, marketing autopilot brief, casting descriptions — add Ananya, drop the four removed — and the office quick prompts and accents). Old `team_job` rows for removed members must still display. No database change, no model-routing change (later specs), no git commits.

</frozen-after-approval>

## Implementation Notes

- Roster rewritten in `src/aos/domain/team/members.py` (chief, engineer, qa Ananya Iyer, manager, producer). Chief gained `files.`, `system.`, `shell.run` and the brief to hand finished code changes to qa. Manager holds an explicit marketing tool list without `make_video` (video stays with the producer).
- Engineer leaves a change uncommitted until QA passes it, because `repo.diff` only shows uncommitted work; then commits to a branch.
- Follow-through: autopilot brief (`app/marketing/autopilot.py`), casting (`app/team/casting.py`), plan_save guidance owner `manager|producer` (`app/execution/catalogue.py`), office maps and a saved-selection fallback plus former-member names for old jobs (`static/floor.js`), stale `@kabir` mentions (`app/intake/router.py`, `docs/MORNING-SETUP.md`), docstrings.
- Even crew counts sit on the orbit diagonals so no unit lands under the core's label.
- Surprise: the naming-rule test forbids the configured assistant name in source (AD-9); fixed a docstring.
- Verified live: `/api/state` lists exactly the 5; `@ananya` answered a repo question via `repo.status` (action_record shows it); office screenshot at 1920x1080 shows 4 units. Gate green (290 tests). No commit, per the owner's standing rule.

## Review Triage Log

- deploy.production held by no member — false for this change: it was unreachable before too and is registered but unimplemented. Rejected.
- QA cannot see committed work (repo.diff is uncommitted-only) — medium, real. Patched via the engineer/QA briefs (QA reviews the uncommitted working tree before the commit).
- repo.run runs package.json scripts only, so QA cannot test Python repos — medium, real, pre-existing tool limit. Deferred (Phase 6).
- No step hands the engineer's change to QA — medium, real. Patched in the chief's brief.
- Manager can delegate to anyone and holds make_video — low/medium. make_video removed (patched); listing the whole crew to delegators is pre-existing, rejected.
- Research promised without a search tool — medium, real. Patched: brief says research comes from the catalogue, insights and fetched pages; quick prompt replaced.
- Autopilot "team.wait while you work" contradicts itself — medium, real. Patched: delegate video, make images, then wait.
- Autopilot ignores plan items — real, pre-existing. Deferred.
- Autopilot marks the day before running — real, pre-existing. Deferred.
- posts_per_day=0 gives a nonsense brief — low, pre-existing, rare. Rejected.
- Autopilot hard-codes "manager" — low, cosmetic. Rejected.
- Saved selection of a removed member — medium, real (the owner had Kabir selected). Patched: falls back to the chief.
- Old jobs show raw keys — low, real, simple fix. Patched with former-member names.
- Colour defined twice (Member.colour vs ACCENT) — low, pre-existing. Rejected.
- Stale `@kabir` in router docstring and MORNING-SETUP.md — low, real. Patched.
- Quick prompts use repo key "ghumr-bazaar" (configured key is "bazaar"), no QA prompt for checking a change — medium, real (QA's first live call failed on it). Patched.
- QA portrait too similar to others; unused old SVG sets — low. Description changed (patched); SVG cleanup deferred to Phase 9.

---
title: 'Company roles: assistant as CEO, owner as boss, CTO / QA Manager / Social Media & Content Manager / Video & UGC Editor'
type: 'feature'
created: '2026-11-30'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-talk-to-team.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner (2026-11-30): "every one should behave like human in office and team like talking to his boss (me). [The assistant] like a CEO and I am the owner, and remove software engineer and get the CTO (chief technical officer) who will take care of all technical things, and QA manager, social media manager/content manager, video editor/UGC video editor."

The roster lives in `src/aos/domain/team/members.py` (`roster()`). The assistant's display name is configuration (`AOS_AGENT_NAME`); never write it in source.

## Boundaries & Constraints

**Always:**

**Keep the member keys** (`chief`, `engineer`, `qa`, `manager`, `producer`) so stored data, threads, assets, office art and URLs keep working. Change titles, briefs, tools and scope only.

**New titles:**
- chief: **"CEO"**
- engineer: **"Chief Technical Officer (CTO)"**
- qa: **"QA Manager"**
- manager: **"Social Media & Content Manager"**
- producer: **"Video Editor / UGC Video Editor"**

Names stay as they are (Dev Malhotra, Ananya Iyer, Meera Kapoor, Zoya Mirza). Update every UI label that shows the old titles: the office cabin plates are live text or painted art, so check; also the team pages, the sections, the rail and fixtures. If an office plate is painted into the scene art, overlay live text on it in the same style, as the status bars do.

**Briefs:** human, with the owner as the boss.
- **Everyone:**
  - "He is the owner and your boss."
  - Talk to him like a capable colleague talks to their boss: respectful, warm, direct, first person, short.
  - Answer his ask first; say honestly what you're doing; push back politely when something is a bad idea; never robotic.
- **CEO:**
  - runs the company for the owner and delegates to the four;
  - reports to the owner;
  - keeps the PC operator tools it already has;
  - handles the owner's personal channel, Explore The Unmapped (`etu`), itself (see the video editor below).
- **CTO:**
  - owns all technical work: every repo, architecture, technical decisions, builds, bugs, infra questions;
  - gets `team.` delegation (`delegates=True`) so it can hand verification to the QA Manager;
  - keeps the repo, file-write and shell tools;
  - still never pushes to main, and still leaves changes uncommitted until QA passes.
- **QA Manager:** same test-only tools and rules. Owns quality: test plans and pass/fail with evidence.
- **Social Media & Content Manager:**
  - business marketing, plans, static posts, captions, publishing, insights, content calendar;
  - hands video work to the Video Editor via team delegation instead of making videos itself (remove `marketing.make_video` from the manager).
- **Video Editor / UGC Video Editor:**
  - business only (GHUMR, GHUMR Bazaar, Railzy): `workspaces=BUSINESS`, `division=Division.BUSINESS`;
  - edits product videos and UGC reels: `marketing.make_video`, `marketing.describe_video`, `marketing.describe_product`, `marketing.product`, `marketing.products`, `marketing.assets`, `marketing.caption`, plus read and memory.
  - It no longer handles the personal channel, because the owner's rule is never to mix business and personal content.
  - Personal (`etu`) work and the Personal Creator Studio route to the CEO instead of the producer. Update `creator_api` / `studio_api` and anything else that assumed producer = etu. Personal data must never reach a business member.

**Seniority (owner, 2026-11-30):** "develop the UI and team with experts, like having about 20+ years of experience".
- Every brief frames the member as a senior expert with 20+ years in their field: CEO/operator, CTO/principal engineer and architect, QA leader, social media and content strategist, video editor and UGC producer.
- They show it through judgment: they anticipate needs, flag risks early, give a recommendation (not a menu), and hold a high quality bar before calling anything done.
- No boasting about years in replies.

**Daily ownership:** the CEO's brief says it handles the owner's day end to end through the team: his work, answers, email, social media, businesses, websites and content. Only tools that actually exist; never claim a capability it lacks; say "not connected yet" instead.

**Office behaviour:** the "talking to his boss" tone applies in chat, Telegram, meeting minutes and approval-card wording. Meeting minutes are written as each person reporting to the owner ("Dev (CTO): …").

**Tests:** update the existing ones for the new titles and scopes, plus:
- the video editor refuses etu work;
- a personal request goes to the CEO;
- the manager delegates a video to the video editor;
- the CTO can delegate to QA;
- the briefs contain the boss framing and no product name.

**Never:**
- No change to member keys.
- No mixing of business and personal content.
- No weakening of approvals.
- No hard-coded product name.
- No git commits, and don't touch the git index.
- No live DB schema change unless additive, with a backup first.

- Decision (owner, 2026-11-30): build continuously; pick recommended options. Main-session decision, to flag to the owner: the Video Editor is business-only and the personal channel goes to the CEO.

</frozen-after-approval>

## Verification

- Gate, tsc and vitest green.
- Live: the overview and team API show the new titles; the office shows them; asking the CTO "what are you working on?" in chat gets a human, boss-addressed reply.

- 2026-12-05: closed on the owner's "flush all pending". Code audit: built and tested (pytest 1192, tsc, vitest 223 green). Remaining live/visual checks moved to deferred-work.md.

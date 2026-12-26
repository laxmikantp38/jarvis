---
title: 'GHUMR social publishing: Meta health, reliable publishing, QA, Telegram approval card, scheduling, dashboard, analytics'
type: 'feature'
created: '2026-12-09'
status: 'approved'
route: 'dispatch'
context:
  - owner spec pasted 2026-12-09 ("JARVIS – Social Media Content Creation, Telegram Approval & Auto Publishing System")
  - d:\projects\jarvis\src\aos\app\marketing\studio.py
  - d:\projects\jarvis\src\aos\adapters\social\meta.py
---

<frozen-after-approval reason="human-owned intent">

## Intent

The owner wants GHUMR social posts to be planned, made, checked, previewed on Telegram, approved by him, published to
Instagram and/or Facebook, verified, and reported back. Most of the pipeline exists: the studio, the Meta adapter, the
approval executor and the Telegram yes/no. This spec fills the gaps found in the Phase 1 audit (2026-12-09). The owner
said "go" to the plan on 2026-12-09.

**Hard rule: nothing reaches a public account without his explicit approval, and no real publish happens at all while
test mode is on.** Test mode is on by default. Turning it off needs his separate OK (not part of this build).

**Owner decisions (2026-12-09):**
- An approval for a post expires after **24 h**; other approvals keep their current 30 min.
- **Three new tables plus reuse** of the existing ones. There is no credentials table: tokens stay in the keyring.
- A scheduled post that is **under 2 h late is published; anything later is put back to him** on Telegram.

**Live account state (2026-12-09):**
- config.toml [ghumr] has facebook_page_id 1296646886864301 and instagram_user_id 17841426433632212 (@ghumr.in).
- Keyring `aos`/`meta_token_ghumr` holds a never-expiring PAGE token, which MetaGraph uses directly.
- `aos`/`meta_token_ghumr_system` holds the System User token it came from.
- The token currently LACKS `instagram_manage_insights` and `read_insights`, so insights calls will fail until he
  regenerates it. This must degrade quietly.

**Team:**
- `manager` (Meera): content and captions, owns publish.
- `producer` (Zoya): video and UGC.
- `qa` (Ananya): gets the new content QA tool.
- `engineer` (Dev): Meta health.
- `chief`: the assistant/CEO, coordinates.

## Phase A: Meta connection health and publishing engine (P2 + P3)

1. **Health check.**
   - What it checks:
     - `debug_token` (validity, type, expiry, scopes, using the token itself);
     - that the Page is readable;
     - that the IG account is readable and linked to the Page;
     - which scopes are missing for each capability (publish: pages_manage_posts plus instagram_content_publish; insights: instagram_manage_insights plus read_insights).
   - Where it runs: once at service start and once a day inside the existing autopilot/daily run (no new always-on worker).
   - What it stores: the result (no secrets) on the existing `social_account` row, or a small state file.
   - Telegram alerts go to the owner when the token is invalid, expired or about to expire (≤7 days), or a publish scope is missing. Alert once per problem per day, not on every check.
   - Error code 190 from any call marks the account unhealthy and alerts.
2. **Fix the false-success and double-post bugs found in the audit:**
   - `marketing.publish` returns ok=True even when every platform failed (app/marketing/tools.py ~44 and ~161).
   - `Studio.publish` does not skip platforms already live (studio.py ~206).
   - Make the tool fail when no platform succeeded and report a partial result honestly. A platform already published for this content version is never published again.
3. **Idempotency.**
   - Each attempt has a key of (asset id, content version digest, platform), recorded in the new `social_publication` table *before* the call. A key with status published or in-flight is never sent again.
   - In-flight rows older than 30 min are re-checked against the platform: if the post exists, mark it published; if not, mark it failed.
4. **Retries.**
   - Retry 429, 5xx, network errors and Meta transient codes (1, 2, 4, 17, 32, 341, 613) with backoff (for example 5 s, 30 s, 2 min) within one attempt budget.
   - Never retry 190 or permission errors.
   - Honour the `x-business-use-case-usage` / `x-app-usage` headers if they are present.
5. **Verify.**
   - Don't report published until it has been fetched back from the platform: IG media `id,permalink,timestamp`; FB post `id,permalink_url`.
   - Store the platform post id and URL. FB is not verified today; add that.
6. **Formats.**
   - Add IG carousel (2–10 images, child containers then parent).
   - Add FB text/link posts (`/{page}/feed` with message and link).
   - Add FB Reels (`/{page}/video_reels` start/upload/finish).
   - Keep the existing IG image/reel and FB photo/video working.
7. **Test mode.**
   - A config flag per brand (e.g. `[brands.ghumr] publish_mode = "test"`, default "test").
   - In test mode, `DryRunPublisher` (adapters/social/dry_run.py) is used instead of Meta, and the whole flow (approval, idempotency, verify, records) runs.
   - Results are clearly marked TEST everywhere: Telegram, UI and the DB status/notes. The URL must not look like a real post.
   - The live mode switch is not exposed in the UI in this build; config only.
8. **New table `social_publication`.** One additive alembic migration after head 0033. Columns:
   - id
   - asset_id
   - content_version (digest)
   - platform
   - idempotency_key (unique)
   - mode (test|live)
   - status (pending|in_flight|published|failed)
   - attempts
   - platform_post_id
   - url
   - error (no secrets)
   - approved_by
   - approval_id
   - scheduled_for
   - published_at
   - created_at / updated_at

## Phase B: content package, QA gate, Telegram approval card, scheduling (P4 + P5 + P6)

1. **Content package on the asset.** Add these fields to the JSON doc, with a version digest over them plus the media sha:
   - campaign
   - ig_caption and fb_caption (falling back to `caption`)
   - hashtags (list)
   - cta
   - link (a ghumr.in product or collection URL)
   - platforms
   - proposed_time
   - format (image|carousel|reel|video|text)

   Meera's tools write them, and the poster style from the last build stays the default look for product posts.
2. **QA gate: new tool `marketing.qa_check`, given to `qa`, with results in the new `social_qa` table.** A package can't be sent for approval until its latest version passes QA.
   - Code checks:
     - image size and aspect per platform (IG 4:5 to 1.91:1, 320–1440 px wide; reels 9:16);
     - video length limits;
     - the link opens (200) and is on ghumr.in;
     - the product exists in the catalogue;
     - no price, discount, % off, stock or "only N left" claims unless they match the live catalogue data;
     - IG caption ≤ 2,200 chars and ≤ 30 hashtags; FB caption sensible;
     - no assistant-internal text (e.g. "as an AI").
   - Spelling and grammar go through the model with a strict JSON verdict.
   - A failure goes back to the manager with the reasons; the owner is never asked to approve failed QA.
3. **Telegram approval card.**
   - Send the actual image (or video, or a carousel as a media group) *with* the card as caption. If it is too long, the media goes first with a short caption and the full text follows immediately.
   - The card shows: campaign, product, IG caption, FB caption, hashtags, CTA, link, platforms, proposed time, QA ✓, TEST/LIVE mode, version short-hash.
   - Buttons, each a real backend action:

     | Button | Action |
     |---|---|
     | Approve both | Approve with platforms = both selected |
     | Instagram only | Approve with platforms = IG only |
     | Facebook only | Approve with platforms = FB only |
     | Edit | Asks "what should change?"; his reply goes to the manager as an edit |
     | Regenerate creative | Sends it back to the manager to remake the image |
     | Reject | Rejects it; a rejected version can never publish |
     | Schedule | Offers time choices (e.g. today 7 pm, tomorrow 11 am, tomorrow 7 pm, or reply with a time) |

   - The approval records the chosen platforms, so publish uses exactly those, never more.
   - Approval rules:
     - it is bound to the content version digest, and any change invalidates it (the executor already does fingerprint binding; extend it to the new fields);
     - it is single-use;
     - a post approval expires after 24 h;
     - only the owner's chat id **and** from_user id (= owner's Telegram user id) count;
     - messages from bots and outgoing messages never count.
   - Every decision is logged: the existing approval_request / action_record / event_log, plus the approval_id on social_publication.
4. **Editing by chat.** "make the caption shorter", "change CTA to Shop Now", "remove the third hashtag", "more premium", "different product image":
   - The manager applies it, which gives a new version;
   - QA runs again;
   - a fresh card is sent;
   - the old approval is dead.

   This is a coded flow: an edit always produces a new version and a new QA, not just model goodwill.
5. **Scheduling.**
   - Stored as `scheduled_for` on the approved publication rows.
   - The existing scheduler loop checks due rows each minute (no new worker).
   - Due and under 2 h late: publish (the idempotency rules apply). More than 2 h late: don't publish; send him a Telegram card ("missed 7 pm: publish now / pick a new time / cancel").
   - Reschedule and cancel work from Telegram and the UI.
6. **Final report to Telegram** after publishing: per platform, published (with link) or failed (honest reason, plus what happens next). If one platform failed and the other succeeded, a retry repeats only the failed one.

## Phase C: dashboard and analytics (P7 + P8)

1. **Social section in the existing React app.** Extend the existing Social.tsx / Studio / Calendar / Approvals pages; don't make a parallel app.
   - **Overview:** both accounts with health (from Phase A), test/live mode, upcoming, pending approval (fix the always-0 count; the audit says `Asset.queued()` is never called), published and failed.
   - **Approval centre:** media preview, full captions, version, QA result, and the same actions as Telegram, with the local-UI approval counted as his (the existing guarded local API). It also shows history: approved, rejected, expired.
   - **Calendar:** scheduled, published and failed posts per day, with reschedule.
   - **Content studio:** reuse the existing Studio. Add per-platform caption fields and platform selection to its preview.
2. **Analytics.**
   - New table `social_insight`: publication id, fetched_at, stage (48h|7d|manual), and metrics JSON with an explicit null for unavailable.
   - Fetched in the daily run only (no new worker). Reuse and merge with the "what works" loop from the poster build (app/marketing/results.py), keeping one source of truth: move it onto the table, or have it read from the table.
   - The UI shows "not available" (with the reason, e.g. "token lacks instagram_manage_insights") distinctly from 0.

## Boundaries

- No real publish in this build. Test mode stays on; live mode is config-only and stays "test".
- Don't post anything to @ghumr.in or the Ghumr Page. Read-only Meta calls (health, reading the account, fetching back a known post) are fine.
- Never print, log, store in the DB or send to Telegram/UI any token.
- Additive DB migrations only. Never drop or rewrite existing tables or rows.
- No new always-on workers. The modules (Meta client, studio, QA) are used only when needed.
- No git commits.
- Never write the assistant's name literally in source, tests or docs (a test enforces this).
- 500-line module cap: app/execution/catalogue.py is at 499, so new tool specs go in their own modules, as what_works.py did.
- Plain, human-style code. Update the existing tests that change; add small tests only for the safety rules:
  - approval invalidated on edit;
  - IG-only publishes IG only;
  - duplicate refused;
  - expired approval refused;
  - a non-owner Telegram user refused;
  - a partial failure retries only the failed platform;
  - test mode never calls Meta.
- Don't restart or quit the live service. The owner controls it, and it is quit right now.

## Acceptance (in test mode)

From Telegram: "create a premium promotional post for GHUMR's latest collection and publish it on Instagram and Facebook". The following happens:
1. The manager makes a poster plus IG/FB captions from real catalogue data.
2. QA passes, or it is fixed and re-checked.
3. A card with the real image and the buttons arrives.
4. "Instagram only" publishes a TEST record for IG only, verified, with a final report.
5. An edit after approval forces a new version, a new QA and a new card, and the old approval is refused.
6. Reject means it never publishes.
7. Schedule, then a due time, publishes once; a duplicate trigger does nothing.
8. A simulated failure on FB with success on IG reports a partial result, and a retry touches FB only.
9. Another Telegram user's tap is refused.

## Verification

- Backend: `.venv\Scripts\python.exe -m pytest -q` (the pre-existing tests/unit/test_telegram_webhook.py failures are known), `ruff check src tests`, `mypy src`.
- Frontend: `npx tsc --noEmit -p .`, `npx vitest run`, `npx vite build --outDir <scratchpad>` (don't overwrite frontend/dist while the owner may open the app).
- Live read-only: run the Phase A health check against the real token and report its findings (expected: valid, never expires, publish OK, insights scopes missing).

</frozen-after-approval>

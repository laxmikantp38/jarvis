---
title: 'Kabir leads the daily marketing run'
type: 'feature'
created: '2026-12-15'
status: 'in-review'
context: []
---

## Goal

Kabir (member `growth`) works all day on the marketing: he plans with Meera and Zoya, puts ONE plan to the
owner on Telegram, and only after the owner approves does Zoya make 3-5 reels and Kabir send each one
through `marketing.publish` (its own approval each). He also brings daily growth ideas (sales, audience).
Nothing is public without a publish approval; paid ads stay off; production is the free motion-edit route.

## Behaviour

1. Morning job (autopilot, `[marketing] lead = "growth"`; `"manager"` keeps Meera's image post as before).
   Order: read report and results, discuss with the team, `growth.propose_plan` (L2 approval whose card shows
   the plan), then production, then one short summary. `plan_approval = false` skips the plan approval.
2. Plan approval. Refused or changes asked: Kabir does NOT stop; he discusses again and sends a DIFFERENT plan
   (gate: not the same text, max `plan_max_per_day` = 4, at least `plan_gap_minutes` = 20 apart, one waiting
   at a time). At the cap the catch-up asks the owner once which direction he prefers. A plan left unanswered
   stays pending (never auto-approved); one reminder after `plan_remind_at`; escalation reminders then calls run.
3. Catch-up (existing tick, no thread): every `catchup_every_minutes` between `autopilot_at` and
   `catchup_until`, no model unless work is outstanding. Short of `reels_per_day` and no lead job open: a
   "finish today's reels" job saying exactly how many remain (only after the plan is approved), or a plan job
   when no plan is approved. At most `catchup_max` production jobs and `plan_max_per_day` plan jobs a day;
   holds on pause, quiet hours, a spent notification budget. Day state in `marketing-catchup.json`.
4. Reel accounting: a reel for today = a video asset with a `marketing.publish` approval requested or granted
   today for IG/FB/YT (`reels_today`). Shown on the Growth page with the plan state.
5. Step budget: the lead's jobs (titles "Daily marketing", "Plan today's reels", "Finish today's reels") get
   `lead_steps` = 120 instead of 30 (`Wiring.step_budget_for`).
6. Granted-approval sweep (`granted_publish.py`, on the tick): a granted, unspent `marketing.publish` approval
   (decided within 24 h, 3 minutes' grace, no job parked on it) is carried out exactly as approved, once
   (remembered in `granted-publish-sweep.json`); a changed post, an unmatched call, or a time over 2 h late is
   not sent and he is told. Cause of the stuck Satin-saree post: the approval was granted, the job resumed and
   ended without calling publish again, and the tap's own fallback only runs when no job holds the approval.
7. Growth ideas, daily: `growth.suggest_idea` (L2 card: idea, key reason, cost), at most `ideas_per_day` = 3,
   a refused idea is not suggested again for `idea_memory_days` = 30 (read back from the approvals).
   Approved: Kabir delegates it; anything outward needs its own approval.
8. Short Telegram: every Kabir message/card is cut cleanly at `message_max_chars` = 500; plan and idea cards
   are compact; max `max_messages_per_day` = 5 messages he starts himself. Rule is in his brief.
9. Call as Kabir: an unanswered plan/idea approval is rung by the escalation as Kabir (voice
   `[voice.members] growth`, live voice `voice_app.voices.growth`), a live short discussion (cap
   `member_call_seconds` = 180). A spoken yes counts only after a read-back and "confirm"
   (`/api/growth/spoken-decision`); refusal/changes go back to Kabir for a new plan. Quiet hours, the switch and
   call limits as today; no call for info messages.
10. Reels: music left empty (never "none") in every brief; QA fails a silent reel (volumedetect below -60 dB);
    a lookbook never opens on a catalogue collage (the "grid on frame 1" cause).

## Config added (defaults)

`[marketing]` lead=growth, reels_per_day=4 (3..5), lead_steps=120, plan_approval=true, plan_max_per_day=4,
plan_gap_minutes=20, plan_remind_at="11:30", catchup_every_minutes=75, catchup_until="22:00", catchup_max=3.
`[growth]` ideas_per_day=3, idea_memory_days=30, message_max_chars=500, max_messages_per_day=5.
`[telegram_caller]` member_calls=true, member_call_seconds=180.

## Verification

`tests/unit/test_kabir_daily_operator.py` (brief, lead switch, clamp, reels count, plan and idea gates,
catch-up, sweep, brevity, call as Kabir, spoken confirmation, first frame, silent QA) and the Growth page
vitest. Nothing was run live.

## Poster-style text (2026-12-17/18)

Reels made by the free motion edit now look like the owner's festive posters
(`assets/design-refs/festive-posters/poster-2..11.png`, written guide `STYLE.md` beside them).

- Per text beat (3 per reel): the brand's real logo at the top, a large italic serif headline
  (1-3 words), a divider with a star, a small serif tagline (max 6 words). They arrive in turn
  (headline rises and fades in, the rule draws out, the tagline follows) and hold.
- Layout is code (`reel_layout`, `reel_layer`, `reel_text`): free area of the photo, never over
  the head zone (words are dropped and a `poster-warning` note kept if no place is clear), a
  warning when over the garment, out of the bottom 20% and the right button column; ink by
  measured luminance (maroon on light, gold/cream on dark), a soft scrim only when needed.
- Brief plumbing: `marketing.make_video` takes `headlines` ("headline | tagline" per line) or
  `headline`/`tagline` in each scene; a plain caption still works as a headline. `reel_words`
  replaces unsafe or generic lines with `reel_copy.suggest` candidates for the product and date.
- Catchy copy rules and safety rules live in `reel_copy` (no prices, discounts, urgency, "AI",
  "UGC", unstated material claims; Christmas and New Year until 5 January, never Diwali).
- `style_guide.condensed(role)` puts the BRIEF block of STYLE.md (about 1,000 characters) into
  the system prompt of the video editor, content manager, growth lead and QA, and into the
  daily run's production brief.
- QA (`reel_qa`) reads the render's `poster-*` notes: fails a reel with no logo, no headline or
  with unsafe words; warns on a missing tagline, a generic, over-long or repeated headline and
  on words near the face or garment.
- Render helper for QA: `reel_check.extract_mid_frames` (ffmpeg), `measured_contrast`, `covers`.
- Publishing fixes made alongside: YouTube accepts the local screen's approval as well as
  Telegram; QA retries flaky page fetches (3 tries); "Approve & publish" sends only to
  platforms not yet live; the missing-caption problem names `marketing.caption`.

---
title: 'Kabir briefs Chiku: command a UGC reel, guide it, review it'
type: 'feature'
created: '2026-12-23'
status: 'implemented, not live'
route: 'dispatch'
context:
  - _bmad-output/implementation-artifacts/spec-chiku-bridge.md
  - _bmad-output/implementation-artifacts/spec-kabir-daily-operator.md
  - assets/chiku-knowledge-pack/LESSONS-FROM-PAST-REELS.md
---

# Kabir briefs Chiku

Chiku reaches this service over Tailscale; this service cannot reach Chiku. So a brief is a
file Chiku pulls. Kabir writes it (`growth.brief_chiku`), Chiku returns the reel with
`job_id` = the brief's `job_id`, Kabir reviews it (`growth.review_chiku_reel`) and only then
does the reel go on to music and the owner's Telegram approval card.

## Pieces

| file | job |
| --- | --- |
| `domain/marketing/brief.py` | `Brief`, the rules (DO/DON'T from the lessons file), `build()` validation |
| `app/marketing/chiku/briefs.py` | `BriefDesk`: outbox files, plan gate, daily cap, sweep (arrived, expired), hold, review |
| `app/growth/chiku_tools.py` | `growth.brief_chiku`, `growth.review_chiku_reel`, `growth.chiku_briefs` (Kabir holds all `growth.*`) |
| `app/marketing/chiku/inbox.py` | sweeps the desk each tick; a briefed reel is held until reviewed |
| `app/marketing/chiku/views.py`, `entrypoints/api/chiku_api.py` | `brief` on each job row; `briefs` (no reel yet) in `/api/chiku/jobs` |
| `frontend/src/pages/Chiku.tsx`, `lib/chiku.ts` | brief line on a row, "waiting for Chiku" list |
| bridge kit `chiku_bridge.py` | `GET /briefs?status=open`, `GET /briefs/<id>`, `POST /briefs/<id>/ack` (same bearer token) |
| `assets/chiku-knowledge-pack/CHIKU-SIDE-INSTRUCTIONS.md` | what Chiku does |

Outbox: `[studio] chiku_outbox` (new, optional), default `<inbox parent>/outbox`.

## Rules

* A brief needs the day's plan approved (same `plan_state` gate as daily_run; not needed when
  `plan_approval` is off or the lead is not growth). First briefs count against
  `reels_per_day` per local day; revisions do not. Expired briefs still count (a Chiku outage
  cannot cause a loop of new briefs).
* Refused at creation: price, urgency, "UGC"/"AI", COD/discount/sale/offer words, Devanagari,
  more than one colourway, a non-ghumr.in product, anything naming a paid generator or ads.
* States: open, acked, returned, accepted, revised, final, expired. No reel within 6 hours:
  expired and Kabir gets a short job. A returned reel Kabir never reviews is released as
  `final` after 6 hours (owner still approves).
* Review: no decision = read the checks (reel validates, same product page, 16-26 s, claims).
  `accept` is refused while checks fail (revise instead) until the revision cap. `revise` with
  feedback writes revision N+1 (`job_id` `<brief_id>-rN`), closes the old inbox job as
  `changes_requested`. Max 2 revisions: the third reel is released as `final` to the normal
  approval card whatever Kabir says.
* Nothing publishes: the road after accept is unchanged (QA gate, ONE Telegram card, owner tap).
  `publish_mode`, paid generators and ads are untouched. No secret is read or logged.

## Not done / limits

* Kabir's "look" at the video content itself is via `marketing.describe_video` (existing tool);
  the desk only checks files, length, product and words.
* Telling Kabir = `team.assign("growth", ...)` short job; if paused or failing it is logged and
  the state is still visible through `growth.chiku_briefs`.

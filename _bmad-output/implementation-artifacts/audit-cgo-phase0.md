# Phase 0 audit: the assistant + GHUMR, before building the CGO

Date: 2026-12-13. Read-only: no code, config or data was changed. Databases were opened read-only
(Jarvis SQLite `mode=ro`; GHUMR Postgres inside `BEGIN READ ONLY ... ROLLBACK`, aggregates only, no
personal data, identity DB not touched). Secrets were checked for presence only.

Evidence labels used below: **Tested** = there is a real record of it working (DB rows, logs).
**Configured** = credentials/settings exist but no proof of use. **Missing** = no code.

---

## 1. Architecture

**Jarvis** (`d:\projects\jarvis`), one Windows PC:
- `run.py` → `ServiceHost` (`src/aos/entrypoints/service/host.py`). A keeper script in the Startup
  folder restarts the service if it dies; a single-instance lock stops a second copy.
- FastAPI on `127.0.0.1:8420` (local only), React + Vite SPA served from `frontend/dist`.
- One ~1 s "tick" thread runs everything scheduled (scheduler, autopilot, scheduled posts,
  automations, alarms, escalation, daily backup, pruning); a 30 s watchdog; per-member thread pools
  (2–3 workers each); Telegram bot (long polling), personal-account client, voice threads.
- SQLite (WAL) at `data/live/aos.db`, 36 Alembic migrations, at head (`0036_social_qa`).
- Hexagonal layout: `domain / app / ports / adapters / entrypoints`; 497 Python files (~69k lines);
  1,738 tests (106 unit files, 9 contract files).

**GHUMR** (`d:\projects\ghumr`, serves ghumr.in):
- Next.js 15 / React 19 / TypeScript, Drizzle ORM on PostgreSQL; one VPS (Nginx + PM2); cron calls
  `POST /api/jobs`. Identity (users, sessions, staff) in its own DB via `src/identity`.
- Routes are thin `route.ts` + `controller.ts`, wrapped by `withApi` (request log `g_api_logs`,
  errors to `g_system_errors`).

## 2. AI employees (all exist; reuse, do not duplicate)

| Key | Name | Title | Can delegate | Main tools |
|---|---|---|---|---|
| `chief` | (configured name) | CEO | yes | team, tasks, files, system, shell, site audit, Telegram call, automations, memory |
| `assistant` | Mona | Personal Assistant | to CEO only | routines, reminders, calls |
| `engineer` | Dev Malhotra | CTO | yes | repo, site, shell, products |
| `qa` | Ananya Iyer | QA Manager | no | marketing QA check, repo read/run |
| `manager` | Meera Kapoor | Social Media & Content Manager | yes | products, captions, plans, images, insights, publish |
| `producer` | Zoya Mirza | Video Editor | no | make_video and video tools |

- Each job runs an agent loop (≤30 steps) through the executor; models are routed per member
  (NVIDIA first, Groq/Cloudflare/Gemini fallbacks); a failing model is paused automatically.
- **There is no CGO.** Meera currently does strategy + content; nobody owns revenue.

## 3. Task queue, memory, Telegram

- **Jobs** (`domain/team/job.py`) already have: owner (member), brief, priority, deadline,
  `depends_on`, `expected_output`, status, parent/origin, attempts, QA link, verification.
  **Missing:** an explicit *acceptance criteria* field (closest is `expected_output`).
- Live: 559 completed, 137 failed, 6 cancelled.
- **Restart recovery is tested in code:** queued jobs re-queue; running jobs are retried once as a
  linked job; jobs waiting on an approval are *closed and their approvals withdrawn* (the docs
  wrongly say "stay parked").
- **Idempotency:** every tool call is fingerprinted; a repeat is refused, across restarts.
- **Approvals:** levels L0–L3 with expiry (posts: 24 h), bound to the exact content version
  (media + caption + hashtags + accounts + time digest; a change is refused). Append-only audit
  (`action_record` 6,362 rows, `event_log` 26k). Escalation: card → text → voice note → up to 3
  Telegram calls, quiet hours respected, call caps.
- **Telegram:** bot with Approve / Decline / Request-changes buttons (tested daily); personal
  account for messages (no buttons, text replies). Slash commands for status, approvals, team, etc.
- **Memory:** per-member conversation threads + rolling summaries; per-workspace long-term memory
  (87 entries, full-text search); a `decision` table (1 row) and `experiment` table (0 used).
  **Missing:** separate executive memory/objectives per executive.

## 4. Social integrations, actual tested status

| Integration | Status | Evidence |
|---|---|---|
| Facebook Page publish | **Tested** | 3 live posts verified on the platform (2026-12-11..13) |
| Instagram publish | **Tested** | 4 live posts verified |
| YouTube (Ghumr channel) | **Configured** | connected and healthy, **0 uploads ever** |
| Post insights (reach, likes…) | **Configured, blocked** | 0 readings; token lacks `instagram_manage_insights` and `read_insights` |
| Meta Ads (Marketing API) | **Missing** | token has `ads_read`/`ads_management`, no code |
| Meta Conversions API | **Missing** | no code in either repo |
| GA4 Data API | **Missing** | no code |
| Search Console | **Missing** | no code; site verification variable is empty on ghumr.in |
| Merchant Center API | **Missing** | no API code (the feed exists on ghumr.in, see 5) |
| Higgsfield (paid video) | **Configured in code only** | keys absent, never used |
| NVIDIA video (Cosmos) | **Not working** | endpoint answers 404 for this key |
| Free video/image pipeline (ffmpeg) | **Tested** | 284 videos, 27 images made |
| Store catalogue reader | **Tested** | sitemap + product pages, used 242 times |

- `marketing.publish` tool history: 6 ok, 12 failed (mostly "write a caption first" — fixed
  2026-12-11), 15 refused as repeats.
- **Bazaar posts go to GHUMR's Facebook/Instagram** (same page ids in config, owner decision
  2026-12-09). Worth re-checking: it mixes two brands' audiences and their numbers.

## 5. GHUMR data availability (live, read-only aggregates)

**Products:** 1,292 published (14 draft). 9,541 variants (8,499 available). **Cost price exists**
for 9,540 of 9,541 (supplier cost); margin is derivable (price − cost, GST rules). Stock quantity
is known for only 593 variants (mostly an in-stock yes/no from supplier syncs).

**Orders, all time (20 rows):**

| Status | Orders | Value ₹ |
|---|---|---|
| Delivered | 4 | 6,372 |
| Refunded | 2 | 2,694 |
| Cancelled | 7 | 12,884 |
| Payment failed | 6 | 10,043 |
| Payment pending | 1 | 939 |

- **Real revenue to date: 4 orders, ₹6,372 gross** (₹79 shipping, ₹300 tax). Last placed order:
  2026-11-22 (three weeks ago).
- **13 of 20 checkouts never became sales** (6 payment failures, 7 cancellations). This is the
  largest visible revenue leak and needs investigating before any ad spend.
- Order items snapshot the supplier cost, so per-order margin is computable.
- **Not stored:** Razorpay fees, supplier shipping cost for drop-ship orders, return/RTO cost →
  *net contribution can only be estimated*.

**Attribution is broken:** the order API accepts `utm`, `trafficSource`, `trafficKind`, but no
browser code ever sends them. All 20 orders are "unknown" source. Today no sale can be tied to
any post, ad or channel.

**Tracking on ghumr.in:** GA4 with Consent Mode and full e-commerce events (view_item … purchase)
— **in place**. Meta Pixel with PageView, ViewContent, AddToCart, InitiateCheckout,
AddPaymentInfo, Purchase (order number as event id, ready for dedup) — **in place**, browser
only. Staff browsers excluded.

**Feeds:** `merchant-feed.xml` (Google Merchant), `meta-catalog.xml`, `chatgpt-feed.jsonl`,
sitemap, IndexNow — exist. Whether Merchant Center accepts the feed is **unknown** (no API).

**Customers:** new vs returning is computable (by account or guest id). Personal data sits in many
store tables → an external API must return aggregates or hashed ids only.

**Marketing data:** 2 coupons (1 used), 0 email/WhatsApp campaigns, 220 notifications (many
WhatsApp ones FAILED/SKIPPED), abandoned-cart emails (6 sent), 1 product review.

## 6. Existing APIs that can be reused

- **Jarvis:** publishing (idempotent, verified read-back), QA gate, Telegram approval cards,
  team delegation, jobs, memory, `decision`/`experiment` tables, finance ledger in ₹ (paise;
  0 rows), AI budgets (USD, 0 set), `/api/reports/money` and `/goals` (built, **no page uses
  them**), site audit, catalogue reader, team chat ("Name, …" addressing).
- **GHUMR:** admin data functions (`src/admin/data/dashboard.ts` — revenue rule already excludes
  cancelled/refunded/returned/RTO), public feeds and listing/search APIs.
- **There is no machine-readable business API.** The only machine credential (`JOBS_SECRET`) can
  trigger refunds and messages, so it must **not** be reused.

## 7. Missing integrations and permissions (owner actions needed)

1. **GA4:** a Google Cloud service account given *Viewer* on the GA4 property (or OAuth consent).
2. **Search Console:** verify ghumr.in (set `GOOGLE_SITE_VERIFICATION`, or DNS), then add the same
   service account as a user.
3. **Merchant Center:** account id + the service account added as a user (Merchant API).
4. **Meta:** re-issue the Page token with `instagram_manage_insights` and `read_insights`; ad
   account id if ads are ever used.
5. **Meta Conversions API:** a dataset (pixel) access token stored on the GHUMR server.

## 8. Duplicate or unnecessary components

- 3 enabled duplicate automations ("8pm call reminder" ×2 + "Weekday 8pm call reminder").
- 54 approvals still marked "pending" though long expired (display noise).
- Two task systems (owner to-dos `task` vs team jobs) and two memory stores (workspace memory vs
  voice memory file) — different purposes, keep, but do not add a third.
- Built but unused: finance ledger, goals, decisions/experiments, commute briefing, modes,
  advisor (`known-issues.md` lists them as awaiting decisions). **The CGO should reuse the
  ledger, decisions and experiments rather than build new ones.**
- ~2,500 lines of decorative animation (`components/fx`) — leave as is; no growth work goes there.
- 9 modules within 20 lines of the 500-line cap (wiring, publishing, router, models, loop, queue,
  team, settings, voice conversation): new CGO code must go in new modules.
- Stale docs (architecture worker count, parked jobs, workforce controls).

## 9. Security and reliability risks

| Risk | Severity | Note |
|---|---|---|
| Single PC runs everything | High | schedules only while it is on; missed runs are reported later, not run "24×7" |
| Backups on the same disk only | High | daily DB backup kept 30 days, no off-site copy; config, keyring, media not backed up |
| Dev PC reaches the live GHUMR DB (`.env.local`), TLS verification off | High | any local script writes to production |
| No scoped read-only credential for GHUMR data | High (for the CGO) | must be created before the CGO reads business data |
| Attribution never captured | High (business) | no ROI can be proven until fixed |
| Secrets | OK | OS keyring (DPAPI), log redaction of every registered secret, API bound to localhost |
| SQLite under many threads | Medium | WAL; whole job documents rewritten per step |
| Held notifications kept in memory while OFF | Low | lost on restart |
| `test_telegram_webhook.py` fails | Low | tests only an example file; fixture broken by the Telegram library |

## 10. Smallest implementation that makes the CGO operational

Principle: one new executive, **one** new data source (GHUMR's own orders), the existing
team/approval/publishing machinery, and a ₹1,000 ceiling enforced in code. Everything else waits
until these produce numbers.

### Step 1 — Fix attribution on ghumr.in (GHUMR repo, small)
- **Business reason:** without a source on each order no campaign can ever be judged.
- **Build:** capture first-touch `utm_*`, `gclid`, `fbclid` and referrer into a first-party
  cookie (consent-aware), send them with create-order (the server already stores them). Make
  every post link the publisher builds carry UTM tags (`utm_source=instagram|facebook|youtube`,
  `utm_medium=social`, `utm_campaign=<asset id>`).
- **Measure:** % of new orders with a known source (target ≥ 80% of orders after release).
- **Accept:** a test order via a UTM link shows that source in admin; a direct order shows
  "direct"; published posts' links carry UTM.

### Step 2 — Read-only GHUMR Business API (GHUMR repo)
- **Business reason:** the CGO must reason from real orders, not from posts.
- **Build:** `GET /api/bi/v1/summary|products|orders|customers` returning aggregates and hashed
  ids only (no names, phones, emails, addresses); own API key (stored hashed, sent as a header),
  read-only DB role, pagination, rate limit, `withApi` logging, every response carrying
  `generated_at`, period and source. Revenue = placed and not cancelled/refunded/returned/RTO
  (the rule admin already uses); refunds and cancellations reported separately; margin from cost
  snapshots, with "fees/shipping not stored → estimate" flagged.
- **Measure:** API numbers equal the admin Sales report for the same period (exact match).
- **Accept:** tests 2, 3, 17, 18 of the owner's list; a request without the key is refused; no
  personal field appears in any response.

### Step 3 — The CGO as a peer executive (Jarvis repo)
- **Business reason:** someone accountable for revenue who challenges weak spend.
- **Build:** a new member `growth` (CGO), peer of `chief`, reporting to the owner; neither can
  overwrite the other's decisions (separate decision history per executive in the existing
  `decision` table). Persona encodes the 12-step loop and the mandatory questions; every
  recommendation is a structured record (opportunity, evidence, segment, product, message,
  channel, cost, expected outcome, risks, confidence, stop condition) with each claim tagged
  *fact / historical / estimate / hypothesis / unknown*. Tools: the Business API (Step 2),
  existing marketing read tools, `team.delegate` to Meera and Zoya, `decision`/`experiment`
  records. Reachable in the team chat ("CGO, …"). Disagreements with the CEO go to the owner
  with both views.
- **Budget:** ₹1,000/month ceiling in the existing ₹ ledger; any spend tool (none exist yet)
  and any recommendation with spend is refused in code above the remaining amount; every spend
  needs Telegram approval.
- **Measure:** recommendations accepted vs rejected; experiments run; revenue from attributed
  orders.
- **Accept:** tests 1, 9, 10, 11, 12, 13, 23, 24 (e.g. the owner proposes "₹500 on a boosted
  post for a product with no views" → CGO disagrees with evidence and proposes a cheaper test).

### Step 4 — Growth page + honest daily/weekly report (Jarvis repo)
- **Business reason:** the owner sees wins and losses the same way, every day.
- **Build:** a "GHUMR Growth" page: actual revenue vs the ₹1,000 30-day target (shown red when
  behind), completed orders, AOV, spend vs ceiling, refunds/cancellations, checkout failure rate,
  orders by source (incl. "unknown"), open recommendations/experiments with status, and source
  health with "last updated" for each (GHUMR API, Meta, YouTube; GA4/Search Console/Merchant
  shown as "not connected"). Daily Telegram report at 21:00 and weekly on Sunday: numbers
  computed in code, one short CGO commentary per report (one AI call), quiet hours respected.
- **Measure:** the owner reads the report (Telegram read state) and acts on ≥ 1 recommendation a
  week.
- **Accept:** tests 19, 21, 22; a stale or failed source shows as stale/failed, never as zero.

### Later phases (after Steps 1–4 produce a baseline)
- **GA4 Data API** (needs owner action 7.1) → traffic, funnel, landing pages.
- **Meta Conversions API** on ghumr.in (server Purchase with the same event id) → better ad
  optimisation if ads are ever run.
- **Meta insights** (owner action 7.4) → which posts drive visits.
- **Search Console** and **Merchant API** (owner actions 7.2/7.3).
- **Meta Ads read** (insights only, never launch without approval).
- Acceptance criteria field on jobs; executive objectives; monthly report.

### First thing the CGO should look at (from this audit, not a recommendation yet)
13 of 20 checkouts failed or were cancelled, and there has been no order for three weeks. Before
spending any of the ₹1,000, the checkout/payment path should be checked (Dev + Ananya), because
traffic bought now would hit the same failure rate.

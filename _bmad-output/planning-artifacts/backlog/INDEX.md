# Backlog Board

**Generated:** 2026-08-10 · **Items:** 10 epics · 73 stories
**Spec:** [`epics.md`](../epics.md) — acceptance criteria live there, not here. This file tracks *status*.
**GitHub:** not yet seeded. Run `gh auth login`, then `pwsh -File scripts/seed-github-backlog.ps1`.

## Status legend

| Mark | Meaning |
|---|---|
| ⬜ | Not started |
| 🔵 | In progress |
| 🟡 | Blocked |
| ✅ | Done |
| ⚪ | Outline — acceptance criteria not written yet, by design |

## Where things stand

| Release | Epics | Stories | Done | Status |
|---|---|---|---|---|
| **R1 — Survive and measure** | 1–3 | 21 | **21** | **Complete** |
| ⏸ Stop and earn | — | — | — | ~4 months, no build |
| R2 — Leverage | 4–6 | 25 | **19** | **Epic 4 done · Epic 5 safety core done · Epic 6 all but speech I/O** |
| R3 — Judgement and reach | 7–9 | 20 | **11** | **Epic 7 and 9 mostly done; Epic 8 needs your decisions** |
| R4 — The office floor | 10 | 7 | **7** | **Complete** |

**2026-11-22 — Team & marketing (beyond the original epics):** eight real agents working in parallel (chief, marketing manager, designer, UGC producer, social manager, engineer, operator, analyst), a live office dashboard with cabins and voice, a marketing studio for ghumr.in and bazaar.ghumr.in (catalogue, branded images, UGC video, IG/FB/YouTube publishing on approval, daily autopilot), full PC control from Telegram with approval taps, autostart at login. Keys to add: see `docs/MORNING-SETUP.md`.

**Next action:** store the keys in `docs/MORNING-SETUP.md`. See the blocked list below. **Blocked and waiting on you:** Epic 5 story 5.12 needs Railzy access; Epic 6 story 6.1 needs a microphone and TTS on the phone rather than this host.

**Epics 1, 2, 3 and 4 are complete.** R2 was pulled forward from month 7 because the system is in daily use now and the ordering question — what to do next — was the live pain.

**Epic 1 is complete.** The system wakes him, nudges on his real routine, says what it missed, spends attention deliberately, and warns about footage while there is still a day to act in.

---

# Release 1 — Survive and measure

*Roughly two months. Full acceptance criteria written. This is the work that starts now.*

## Epic 1: It wakes me up

Nudges fire on the real routine from a service that starts itself on boot and survives reboot without a login. **Usable alone** — after this epic the system reaches out every day without anything being opened.

**Covers:** FR-25–FR-32, FR-30 (Telegram), FR-54 (footage warning), FR-93–FR-97

| | Story | Status | Notes |
|---|---|---|---|
| 1.1 | Start on boot and say hello | ✅ | `run.py` bootstrap, Task Scheduler, single-instance lock, welcome |
| 1.2 | Keep configuration and secrets out of the code | ✅ | `AGENT_NAME`, keyring, CI naming gate, provider port |
| 1.3 | Schedule my routine | ✅ | Persistent triggers, 06:00 / 07:30 / 09:10 / 20:00, UTC + DST safe |
| 1.4 | Reach me on Telegram | ✅ | Long polling, duplex adapter, dev stub adapter |
| 1.5 | Don't spam me | ✅ | Classes, dedupe keys, quiet hours, daily budget |
| 1.6 | Tell me what you missed | ✅ | Heartbeat, catch-up, one clear summary, setup notice |
| 1.7 | Warn me before tonight's reel has no footage | ✅ | Morning warning, not an 23:10 discovery |

## Epic 2: It knows my work

Messages on Telegram become understood and remembered — routine, projects, tasks, stable facts. State survives restart and restore is proven.

**Covers:** FR-42, FR-43, FR-44, FR-73, FR-74, FR-75, FR-87

| | Story | Status | Notes |
|---|---|---|---|
| 2.1 | Remember who I am and how my week runs | ✅ | User partition, structured routine, classification mandatory |
| 2.2 | Capture a task from a message | ✅ | Task model, one project per task, append-only events |
| 2.3 | Organise my work into projects | ✅ | + **Ghumr** seeded, objective blank pending your description |
| 2.4 | Ask it what I've got on | ✅ | Grounded answers citing partition and record count |
| 2.5 | Keep client work off hosted models | ✅ | Routing-layer enforcement, most-restrictive default |
| 2.6 | Survive a restart, and prove I can restore | ✅ | Drill passes: integrity checked, rows counted |
| 2.7 | See it in a browser | ✅ | 14 sections, loopback verified, URL printed on start |

## Epic 3: It follows the money

Log an earning or expense in seconds; see required pace, trajectory, gap and net; get told early when the numbers stop adding up.

**Covers:** FR-6–FR-11, FR-80–FR-86, FR-98–FR-104

| | Story | Status | Notes |
|---|---|---|---|
| 3.1 | Log an earning in seconds | ✅ | ≤3 inputs, inferred stream, integer paise |
| 3.2 | Log an expense the same way | ✅ | Categories, project attribution, recurrence auto-generates |
| 3.3 | Set any goal, not just a money one | ✅ | Deleting every goal leaves a working system |
| 3.4 | See required pace and where I actually am | ✅ | `insufficient_history` below 14 days; Actual only in trajectory |
| 3.5 | Tell me when it doesn't add up | ✅ | Names what must change; raised at most weekly |
| 3.6 | Show me net, not just gross | ✅ | Per-project profitability, bleed flagged, cancel candidates |
| 3.7 | Propose the split once there's evidence | ✅ | Proposal only, never auto-applied |

---

# ⏸ Stop and earn

*No build work. R1 runs daily and reports weekly whether the target is still reachable. Resume when that question has resolved.*

---

# Release 2 — Leverage

*Month 7+. Outlines only — acceptance criteria are written when the release begins, against a system four months of real usage will have reshaped.*

## Epic 4: It tells me what to do next

A realistic daily plan that respects fixed commitments and leaves buffer, and one answer with reasoning whenever asked.
**Covers:** FR-1, FR-2, FR-12–FR-24

| | Story | Status | Notes |
|---|---|---|---|
| 4.1 | Score every task against my goals | ✅ | Nine factors, estimates at half weight, full breakdown kept |
| 4.2 | Sort my backlog into do-now, this-week, scheduled and delete | ✅ | Bands are thresholds; nothing claims live-user harm unprompted |
| 4.3 | Build me a realistic day | ✅ | Real Tue–Sat week, 20% buffer, estimates never compressed |
| 4.4 | Protect the time that never gets protected | ✅ | Protected blocks placed before score ordering |
| 4.5 | Ask what to do right now | ✅ | `now`, `now 20` — one answer, or an honest "nothing" |
| 4.6 | Tell me when I'm about to waste an evening | ✅ | Band gap only, said once, ends "Your call." |
| 4.7 | Replan when the day breaks | ✅ | `replan` from the current moment, names what the day cost |
| 4.8 | Explain any ranking | ✅ | `why <n>`, /ranking — arithmetic and which inputs are guesses |

## Epic 5: It does work when I ask

Executes approved work — nothing above a safe local draft without approval, everything audited.
**Covers:** FR-34–FR-41, FR-45, FR-76–FR-79, FR-90–FR-92

| | Story | Status | Notes |
|---|---|---|---|
| 5.1 | Refuse anything not in the registry | ✅ | Registry fails closed; unregistered and disabled both refused |
| 5.2 | Ask before you act | ✅ | Default L2; prompt names action, target and what cannot be undone |
| 5.3 | Approve from wherever I am | ✅ | Any channel, except L3 - local UI only, enforced on the real channel |
| 5.4 | Never act twice | ✅ | Fingerprint guard; approvals spent on use, expiry from the clock |
| 5.5 | Read my repositories | ✅ | repo.status/read/search/diff over configured repos |
| 5.6 | Draft and file, but don't push | ✅ | branch+commit L1 (never main); push, PR, issue L2 |
| 5.7 | Work with my files and the web | ✅ | Configured roots, web.fetch, hosted web search |
| 5.8 | Treat what you read as data, not orders | ✅ | Tool output wrapped and fenced; attempts recorded, not silent |
| 5.9 | Tell me the truth when it fails | ✅ | Partial names both halves; a failure must say what failed |
| 5.10 | Show me everything you did and who approved it | ✅ | action_record append-only at the database, verified live |
| 5.11 | Show me who's working | ✅ | Five desks derived from the action log; list view is the default |
| 5.12 | Know what's wrong with Railzy | ⚪ |

## Epic 6: I can use it in the car

Spoken commute briefing; create, reschedule and ask by voice without touching a screen.
**Covers:** FR-57–FR-62

| | Story | Status | Notes |
|---|---|---|---|
| 6.1 | Talk to me on the drive | 🟡 | Deferred - needs a mic and TTS on the phone, not this host |
| 6.2 | Brief me before I arrive | ✅ | Briefing composed and budgeted; 20s of speech against a 90s ceiling |
| 6.3 | Change my plan by voice | ✅ | Voice-shaped commands answered through the one intake path |
| 6.4 | Know where I am | ✅ | Five modes inferred from his real week; override dies at the next boundary |
| 6.5 | Never make me look at a screen mid-drive | ✅ | No reply ends in "check the screen"; L3 already refused off-device |

---

# Release 3 — Judgement and reach

## Epic 7: It advises me

Recommendations with evidence, a decision journal, experiments that conclude, and a weekly review ending in exactly three focus items.
**Covers:** FR-3, FR-4, FR-5, FR-46–FR-50, FR-63–FR-72

| | Story | Status | Notes |
|---|---|---|---|
| 7.1 | Show your working | ✅ | Every score carries its arithmetic and says which inputs are guesses |
| 7.2 | Disagree with me when the data supports it | ✅ | `stop`, the wasted-evening warning, and signals that name the evidence |
| 7.3 | Remember why we decided things | ✅ | `decide X because Y`; reasoning mandatory. `why did we <thing>` recalls it |
| 7.4 | Tell me when a past decision has expired | ✅ | Date and threshold triggers; `revisit if users passes 4000` parsed |
| 7.5 | Run experiments that actually conclude | ✅ | Baseline mandatory up front; inconclusive is a first-class verdict |
| 7.6 | Learn how wrong my estimates are | 🟡 | Prior experiments are cited, but estimate-vs-actual needs time tracking |
| 7.7 | Brief me each morning and review each night | 🟡 | Commute briefing done; the 22:30 end-of-day review is not built |
| 7.8 | Give me three things a week, not twenty | ✅ | Weekly review ends in exactly three, chosen not listed |
| 7.9 | Call out what I keep avoiding | 🟡 | Proliferation fires on real data; postponement needs a reschedule command |
| 7.10 | Show me where my time actually went | ⬜ | Needs time tracking, which nothing records yet |

## Epic 8: It reaches me anywhere 🟡

WhatsApp nudges, a ringing wake-up call, and a phone view of the latest encrypted screen capture.
**Covers:** FR-30 (WhatsApp), FR-33

> **Story 8.2 is done and needs nothing from anyone.** The 06:00 wake escalates
> message → insist → an audible alarm on this machine, and any inbound message
> stops it. FR-33 left the mechanism open; the local alarm was chosen because it
> costs nothing, needs no account, and is the only option that works while the
> machine is the thing already running.
>
> **Stories 8.3–8.5 are not started, deliberately.** The screen relay puts a
> capture of this machine on a rented server. Freelance client work happens on
> this machine, so that is a confidentiality decision rather than a technical
> one, and it is yours to make.
>
> **Blocked on external lead time.** WhatsApp Business API verification through a BSP, a second number (the Business Platform number cannot be a personal WhatsApp number), and pre-approved templates for messages outside the 24-hour service window. **Worth starting the paperwork early** — it runs in parallel with everything else.

| | Story | Status | Notes |
|---|---|---|---|
| 8.1 | Nudge me on WhatsApp | 🟡 | Blocked on a WhatsApp Business account, a second number and templates |
| 8.2 | Actually wake me up | ✅ | Message, insist, then a real alarm on this machine; any reply stops it |
| 8.3 | Put a courier on a server that can't do anything | ⬜ | Needs a server and your decision - see the note below |
| 8.4 | Let me see my screen from my phone | ⬜ | Puts your screen on a server; not built without your call |
| 8.5 | Command it from anywhere | ⬜ | Follows 8.3 |

## Epic 9: The reel ships itself

Content calendar, per-platform generation, shipping reduced to a single approval.
**Covers:** FR-51, FR-52, FR-53, FR-55, FR-56 *(FR-54's warning already ships in Story 1.7)*

| | Story | Status | Notes |
|---|---|---|---|
| 9.1 | Track every piece of content through its lifecycle | ✅ | Idea captured in four words; everything after it optional |
| 9.2 | Show me the calendar and what's missing | ✅ | Seven-day calendar; days with nothing ready are named with a reason |
| 9.3 | Draft titles, hooks, descriptions, tags and captions per platform | 🟡 | Copy is stored and gaps flagged per platform; generation needs a model |
| 9.4 | Reduce shipping to one approval | ✅ | One bundle with every platform's copy, marked NOT READY when short |
| 9.5 | Learn what actually performs | ✅ | Manual entry; patterns cite sample size and read provisional under 5 |

---

# Release 4 — The office floor

## Epic 10: The office floor

The isometric office as the full agent surface. *Story 5.11 already covers the functional need with a list view — this epic is the surface itself.*
**Covers:** FR-88, FR-89

| | Story | Status | Notes |
|---|---|---|---|
| 10.1 | Build the isometric floor | ✅ | CSS transform, no canvas or animation loop; flattens on mobile |
| 10.2 | Give every role a recognisable person | ✅ | Five roles, each a lens over the tool registry by prefix |
| 10.3 | Make assignment visible | ✅ | Desk shows state, what it is on, elapsed, and today's count |
| 10.4 | Make approvals arrive at my desk | ✅ | Owner's corner links to /agent, where L3 is granted |
| 10.5 | Light the room | ✅ | Stripe per state - idle dim, working green, blocked red |
| 10.6 | Handle a real floor, not a demo | ✅ | Fixed seats so the room never rearranges; expiry honoured |
| 10.7 | Stay cheap enough to leave open all day | ✅ | Static HTML, no polling, no framework - free to leave open |

---

## Standing rules for every story

A story is not done unless it also satisfies the architecture invariants it touches. The ones that bite most often:

- **AD-9** — `grep -ri jarvis` returns nothing outside the config default and message templates. CI enforces it.
- **AD-20** — module ≤400 lines (CI fails >500), function ≤50, params ≤5, complexity ≤10, nesting ≤4.
- **AD-24** — confidentiality fails closed. No permissive default anywhere.
- **AD-8** — events, execution log and audit log are append-only *at the storage layer*, not by convention.
- **AD-2** — no ORM or driver type escapes an adapter into `domain/` or `app/`.
- **AD-1** — no LLM call in scoring, pace arithmetic or scheduling. Those are pure functions.

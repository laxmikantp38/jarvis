# Jarvis AI Virtual Company: audit and phased plan

Date: 2026-11-28. Scope: the two specs ("Final Master Development Specification v2.0" and "UI/UX Implementation
Specification") and the two design boards in Downloads. This document is the Phase 1 deliverable both specs ask
for: what exists, what is reused, what is improved, what is new, and in what order.

## 0. Owner decisions (2026-11-28)

| Decision | Choice |
|---|---|
| Frontend | React + TypeScript + Vite + Tailwind + React Three Fiber + Drei, built to static files served by the existing FastAPI (no Next.js server) |
| Team | Jarvis + exactly four employees. Developer = Dev (engineer); QA = new; Social Media Manager = Meera, absorbing the social, designer and analyst tools; UGC Video Creator = Zoya. PC control (operator) moves to Jarvis. More employees addable from config. |
| 3D avatars | Free CC0 animated human models (e.g. Quaternius) |
| Order | Phase 0 safety fixes, then Phase 1 core engine, then the rest in plan order |

## 0.1 Design references (received 2026-11-28)

`designs/` holds the owner's boards: 01 all pages overview, 02 page layouts grid, 03 detailed page designs,
04 virtual office + design system, 05 virtual company board, 06 operations command center. They are the visual
target for Phases 4 and 5 (concept references, not pixel specs). Rules when building from them:
- Layout, sidebar, top bar, page structure, glass panels, colours and type follow the boards; Inter / Plus Jakarta
  Sans; palette from the boards (navy #071321/#102D49, cyan #00BFFF, accent red #D83242, purple for creative work).
- Every number comes from real data; the sample metrics on the boards are never shown.
- The centre figure is an original holographic core or avatar, never the Iron Man helmet (Marvel's design).
- Employee names and photos come from the team roster (Dev, Ananya, Meera, Zoya), not the boards' sample names.
- The product name is `AOS_AGENT_NAME` from `.env`, never hard-coded.

Order change: the interface (Phase 4) and the 3D office (Phase 5) move up to follow Phase 1, because the boards
are ready and the remaining Phase 1 pieces (event stream, projects) feed them directly. Phases 2 and 3 follow.

## 1. What already exists (audited, with evidence in the codebase)

| Area | State today | Verdict |
|---|---|---|
| Backend | Python 3.13, FastAPI on 127.0.0.1:8420, hexagonal `src/aos` (domain / app / ports / adapters), 290 passing tests, ruff + mypy gate | **Keep**: extend, do not rewrite |
| Database | SQLite (WAL) + Alembic, 20 tables, migration 0009; live DB 340 KB with real rows | **Keep** for local; Postgres only for an optional cloud mode |
| NVIDIA | Key in Windows env var `NVIDIA_API_KEY` (+ keychain copy); adapter `adapters/model/nvidia.py` live on `nemotron-3-ultra-550b`; 30 models reachable | **Works**; needs a router (below) |
| Team | 8 members (chief, manager, designer, producer, social, engineer, operator, analyst), per-member tool limits, threaded jobs, delegation with cycle guard, `team_job` table | **Partial**: no QA, no durable queue, open jobs fail on restart, no pause/retry/cancel/dependencies |
| Permissions | L0 to L3 levels, single-use approvals with expiry, executor with duplicate guard, append-only `action_record`, L3 only from the local UI | **Works**: the backbone for owner approvals |
| Model routing | One global model for every agent; `ModelRouter` exists but is unused; tokens summed per job, no cost | **Missing**: per-agent routing, fallback, usage and cost ledger, health checks |
| Scheduler | Persistent `trigger` table, daily and weekday recurrence, catch-up after downtime, critical alarm escalation with a local beep | **Partial**: no one-time or monthly, no snooze, no creation from chat, triggers cannot start jobs |
| Telegram | Long polling, owner chat-id filter, same brain as the web UI, Approve/Deny buttons, voice notes in (needs OpenAI key), files and videos out (49 MB) | **Partial**: slash commands are dropped, no Request-changes, no voice out, no rate limit |
| Notifications | Policy with budgets, quiet hours, modes | **Partial**: batched items never delivered; team messages bypass the policy |
| Always-on | Startup-folder VBS restart loop + single-instance lock | **Partial**: no hang watchdog, no health endpoint, no crash alert, no log rotation, no scheduled backups |
| Marketing | Studio + daily autopilot; real catalogues for GHUMR and Bazaar from each site's sitemap and JSON-LD; brands kept separate by key | **Works**; one title-parsing bug |
| Video | Kling (fal) image-to-video, OpenAI TTS, FFmpeg finishing at 1080x1920 with logo and end card; slideshow fallback | **Partial**: no fal or OpenAI key stored, so both live MP4s are silent slideshows; no timed subtitles, no music, no aspect choice, no QA checks |
| UI | Server-rendered pages + vanilla JS, 2 s polling, HUD theme, 2D orbit office | **Partial**: no 3D, no kanban, no studio editor, no real-time push |
| Social publishing | Meta (FB + IG Reels) and YouTube Shorts adapters | **Not connected**: no page ids or tokens |

## 2. Risks to deal with first

1. **Much of the code has never been committed.** Team, marketing, media, social, the office UI and migration 0009
   are untracked in git. One bad clean-up would lose them for good. A backup comes before any change.
2. **Two endpoints return HTTP 500**: `POST /ask` and `POST /agent/decide`. The latter is the only place an L3
   approval can be granted. Cause: `python-multipart` is not installed.
3. **No live backups and no log rotation.** Backups only run from the CLI; one log file grows for as long as the
   process runs.
4. **The dev database is stuck at migration 0004.**
5. **`.env` is not in `.gitignore`.** No `.env` exists today, but the spec's examples would create one.

## 3. Where the specs conflict with what is here, and the recommendation

| Spec says | Recommendation | Why |
|---|---|---|
| Next.js | React + TypeScript + Vite + Tailwind + React Three Fiber + Drei, built to static files and served by the existing FastAPI | A local single-user app gains nothing from a Next.js server, which would be one more process to keep alive. Same React/R3F code either way. |
| PostgreSQL + Redis + BullMQ | SQLite tables as a durable job queue and event log; Postgres only in the optional cloud mode | One machine, one process; a DB-backed queue survives restarts without extra services. SQLAlchemy keeps Postgres a configuration change. |
| Telegram webhook | Keep long polling locally; webhook only in cloud mode | Webhooks need a public HTTPS URL; polling works behind a home router. |
| Iron Man helmet at the centre (design board) | An original holographic Jarvis core or avatar | The helmet is Marvel's character design. |
| Photoreal people as in the boards | Real-time GLB avatars (stylised-realistic) | The boards are rendered images; real-time 3D in a browser cannot match them, and the people need licensed models. |
| Telegram voice call alarms | Telegram voice messages + repeat until acknowledged; an optional phone call via a telephony provider (e.g. Twilio) | The Bot API cannot start calls. The spec already says this. |
| Desktop application | The dashboard opened as an Edge app window at login (no browser chrome) | No Electron to build or maintain. |

## 4. What needs to come from the owner (cannot be invented)

| Need | For | Status |
|---|---|---|
| `fal_key` | AI creator footage (Kling image-to-video) | Not stored |
| `openai_api_key` (or another TTS/STT provider) | Voiceovers, Telegram voice alarms, voice-note transcription | Not stored; NVIDIA's catalogue on this key has no TTS, STT or video models |
| Meta page ids + tokens, YouTube refresh token | Publishing | Not connected |
| GitHub token (or `gh` login) | Developer agent pull requests | To check |
| 3D avatar models (see the decision) | Virtual office | None |
| `ghumr-logo-h56.webp` | The spec names it; the repo has `assets/brands/ghumr/logo.png` | To confirm which file is official |

## 5. NVIDIA model routing (models verified on this key)

| Work | Model | Fallback |
|---|---|---|
| Jarvis manager, planning | nvidia/nemotron-3-ultra-550b-a55b | mistralai/mistral-large-4-1t-a52b |
| Developer | moonshotai/kimi-k3.1-pro (to be tested for tool calling) | poolside/laguna-xs-2.1, then nemotron-3-ultra |
| QA | nemotron-3-ultra | kimi-k3.1-pro |
| Social Media Manager, UGC scripts | mistral-large-4 | nemotron-3-ultra |
| Product photos (vision) | nvidia/nemotron-3.5-super-vl-120b-a12b | none (skip vision) |
| Quick replies, routing | nvidia/nemotron-3.5-lightning-30b-a3b | nemotron-3.5-bolt-e4b |
| Project memory search | nvidia/nemotron-3.5-embed-8b | nemotron-3.5-embed-1b |
| Hindi / Hinglish | nemotron-3-ultra; riva-translate-4b for translation | none |
| Content safety before publishing | nvidia/nemotron-3.5-content-safety | none |

Every choice above is configurable per agent in the AI Control Center; nothing is hard-wired.

## 6. Phased plan

Each phase ends with the app running, the test gate green, and every new feature checked end to end. A phase
is not done because its screen exists.

**Phase 0: Safety and fixes (small, first)**
Back up the live DB and snapshot the untracked code; install `python-multipart` (fixes the two 500s); schedule
daily backups; rotate and prune logs; add `.env` to `.gitignore`; bring the dev DB to head.

**Phase 1: Core engine**
- One durable task model replacing in-memory job state: the spec's statuses (Created to Cancelled), project,
  priority, deadline, dependencies, expected output, approval requirement, attempts, logs. A DB-backed queue that
  resumes after a restart instead of failing.
- Pause, resume, cancel, retry (retries as new linked attempts, so the duplicate guard still holds).
- A persistent event log (`agent.*`, `task.*`, `approval.*`, `video.*`, `alarm.*`, `system.*`), pushed to the UI by
  Server-Sent Events with reconnect.
- Projects: GHUMR and GHUMR Bazaar as first-class workspaces with their own memory, separate from each other.
- Model router: per-agent model, fallback, retry, timeout, health check, usage and cost ledger, budget limits.
- Team: Jarvis + the four employees (see the decision), new employees addable from config.

**Phase 2: Always-on**
Health endpoint and hang watchdog; Telegram message on startup, crash and recovery; emergency stop and global
pause (scheduler, autopilot, workers); dashboard opens as an app window at login.

**Phase 3: Telegram and alarms**
Slash commands (/start /help /status /projects /team /tasks /approvals /reports /ghumr /bazaar /videos /alarms
/pause /resume /stop); alarms (one-time, daily, weekly, monthly, custom; Asia/Kolkata; snooze, done, repeat until
acknowledged; missed-alarm rules) created from chat, voice or form; voice-message alarms (needs a TTS key);
approvals with Preview / Approve / Reject / Request changes; all notifications through the one policy; scheduled
daily, evening and weekly briefings.

**Phase 4: New interface shell**
React app with the collapsible sidebar (13 sections), top bar (breadcrumbs, project selector, notifications,
connection status), persistent command bar (text + push-to-talk; Hindi, Hinglish, English), Command Center, Task
Manager (kanban, list, timeline), Team, Projects, AI Control Center, Alarms, Notifications, Settings. Real data
only. Old pages stay reachable until each has a replacement.

**Phase 5: 3D Virtual Office**
React Three Fiber scene: central Jarvis control room, four cabins, owner cabin, meeting room; avatar animation
states driven only by real events; click an employee for the detail panel (assign, pause, resume, logs); 2D
fallback when WebGL is unavailable.

**Phase 6: Employees doing real work**
Developer on real repos (isolated branches, commits, pull requests; pushing and deploying need approval); QA
running the repo's tests and Playwright independently and reporting; Social Media Manager producing real content
plans into the calendar; the manager planning, delegating, checking and asking for approval.

**Phase 7: Content Studio and real video**
Product picker from the real catalogue; concept, script and storyboard editors; footage, voice and music adapters
(provider-independent); timed subtitles; 9:16, 1:1 and 16:9 renders; automatic QA (file opens, duration,
resolution, audio present, black frames); approval; download; delivery to Telegram.

**Phase 8: Marketing calendar, Development Center, Reports**
Idea to Published workflow on a weekly and monthly calendar; GitHub branches, PRs, build and test logs, deploy
history; reports on tasks, QA pass rate, videos, model cost, uptime and alarms, from real data.

**Phase 9: Clean-up, security, cloud mode**
Remove confirmed dead code (candidates: the old `/office` page, unused `ConsoleNotifier`, the dead single-agent
path, duplicate multipart encoders, duplicate approval endpoint) after backups and regression runs; never drop
tables or business data without approval; security review; an optional cloud deployment (VM + Postgres + Telegram
webhook) so the team keeps working while the PC is off.

## 7. Known limits (stated up front)

- A Jarvis that runs only on this PC stops when the PC is off. Phase 9 adds the optional cloud mode.
- Real AI footage and voice need paid provider keys; without them the studio renders slideshows with captions.
- The 3D people will be real-time avatars, not the photoreal people in the design boards.

## 8. Owner direction for the interface (2026-11-28)

- Only the new interface. Its pages live at the root (no `/app` prefix): `/`, `/office`, `/projects`, `/team`, `/tasks`,
  `/content`, `/calendar`, `/dev`, `/reports`, `/ai`, `/alarms`, `/notifications`, `/settings`, `/approvals`.
- Every original feature is kept and moved into the new sections in the new theme (no table is dropped):
  routine alarms → Alarms & Scheduler; reels/footage/content pipeline → Content Studio + Marketing Calendar
  (its own project); goals, revenue/expenses, decisions, experiments, weekly review → Reports & Analytics;
  Today plan/ranking and commute briefing → Command Center + Reports; personal tasks, facts, other projects →
  Task Manager + Projects.
- Each old server-rendered page is deleted once its new section is live and verified; truly dead code
  (old office, unused notifier/ports, confidentiality router, duplicate helpers, removed-member avatars) is
  deleted after a backup.

# Architecture

One Python service runs everything on the owner's Windows PC: the scheduler, the team of AI employees, the
AI gateway, the local web interface, Telegram, and the voice. A React interface is built into
`frontend/dist` and served by the same service. A separate light process opens that interface in a native
desktop window.

## Overview

```
              Owner
   ┌────────────┼──────────────┬───────────────┬──────────────┐
   │            │              │               │              │
 Telegram     Telegram       Desktop app     Voice (PC mic)  CLI
 bot          account +      (pywebview,     wake word,      run.py say
 (buttons)    caller         run.py app)     Gemini Live
   │            │              │ HTTP 127.0.0.1:8420         │
   └────────────┴──────┬───────┴───────────────┴──────────────┘
                       ▼
        ┌─────────────────────────────────────────────────────┐
        │ Service host (entrypoints/service/host.py)          │
        │  intake router ─► team (jobs, workers, agent loop)  │
        │        │              │            │                │
        │        │         tool executor   AI gateway         │
        │        │      (levels, approvals) (registry, ladder,│
        │        │              │            breaker, budgets)│
        │  scheduler / alarms / automations / escalation      │
        │  event bus ─► event_log + live SSE stream           │
        │  FastAPI interface (entrypoints/api) + React build  │
        └──────────────┬───────────────────────┬──────────────┘
                       ▼                       ▼
          SQLite data/<env>/aos.db     OS keyring (service "aos")
          backups/<env>/aos-YYYY-MM-DD.db
                       │
                       ▼
          Model providers (NVIDIA, Groq, Cloudflare, ...), ElevenLabs,
          NVIDIA speech/vision, Gemini Live, Groq Whisper, Telegram
```

## Layers

Code lives in `src/aos/`. Dependencies point inwards: entrypoints build adapters and pass them to app
services; app services use domain types and port protocols; the domain imports nothing outside itself.

| Layer | Folder | Holds |
|---|---|---|
| Domain | `domain/` | Plain records and rules, no I/O: team roster and personas (`domain/team`), permission levels and approvals (`domain/execution`), AI registry records and budgets (`domain/ai`), jobs, workspaces and social accounts (`domain/work`), event types (`domain/events`), schedules and triggers. |
| App | `app/` | Use cases: the AI gateway (`app/ai`), the team and job queue (`app/team`), the agent loop (`app/agent`), tool catalogue and executor (`app/execution`), intake routing (`app/intake`), scheduling, alarms and automations (`app/scheduling`), escalation and notifications (`app/notification`), events and activity (`app/events`, `app/activity`), system state, health and watchdog (`app/system`), marketing, evals, backups (`app/maintenance`). |
| Ports | `ports/` | `Protocol` interfaces the app depends on: persistence repositories, channels, the model, notifier, caller, instance lock and other system services. |
| Adapters | `adapters/` | Implementations: SQLite repositories (`persistence/sqlite`), Telegram bot, account and caller (`channel`), model providers (`model`), media (ElevenLabs, NVIDIA speech and vision, ffmpeg), desktop control (`desktop`), social publishers (`social`, plus a dry-run publisher), web fetch and site audit (`web`), keyring, settings, file lock and heartbeat (`system`). |
| Entrypoints | `entrypoints/` | `service/` (the host and the wiring that builds the runtime), `api/` (FastAPI routes, one module per area), `cli/` (operator commands, `eval`, `telegram-login`). |
| Desktop window | `desktop/` | The pywebview app window (`python run.py app`), its single-instance check and autostart shortcuts. |
| Voice engine | `voice_app/` | The in-service voice: wake gate, clap detection, transcription, Gemini Live session, audio, tools. |

Code limits are enforced by ruff (`pyproject.toml`): at most 5 arguments, 50 statements and 10 branches
per function, and type annotations everywhere (mypy strict).

## The service host

`python run.py` prepares the install (virtual environment, dependencies, interface build, `config.toml`,
data folders, `alembic upgrade head`) and then starts `aos.entrypoints.service`, which runs
`ServiceHost.run()` (`entrypoints/service/host.py`).

**Start, in order:** configure logging (`logs/<env>/`) → take the single-instance lock
(`data/<env>/instance.lock`; a second copy exits with code 2) → build the runtime (`wiring.build`) →
install signal and Windows shutdown handlers → print the online banner → report downtime (from the
heartbeat) → prune old inbound records → seed projects, social accounts, goals, the built-in automations and
the routine, then let the scheduler catch up on what came due while the PC was off → start channels →
start the interface on `127.0.0.1:8420` → start the voice → report a crash recovery (if the last run did
not stop cleanly) and start the watchdog.

**The loop** runs on its own thread, once a second. Each pass: scheduler tick, footage watch, marketing
autopilot, automations tick, alarms (`waking`), release held notifications, escalation tick, the daily
backup, pruning (model usage after 90 days, events after 30 days), event bus flush, heartbeat. While the
system is switched OFF the scheduler, automations, notification release and escalation hold back (see
[permissions.md](permissions.md#onoff-switch)).

**Watchdog and health.** A watchdog thread looks every 30 seconds for a stopped scheduler (it restarts the
loop), a job that went quiet, and a nearly full disk, and reports each problem at most once an hour. It
never kills a job. `GET /api/health` reports database, scheduler tick, workers, model, Telegram and disk.

**Stop.** Ctrl-C, SIGTERM, closing the console, logoff and shutdown all stop cleanly: a `system.stopped`
event, a goodbye, removal of the run marker (so the next start does not report a crash), then the watchdog,
voice, event bus, interface, channels and team shut down.

## Intake: one path in

Every inbound message, whatever carried it, goes to `intake.handle` (`app/intake/router.py`): the Telegram
bot (`telegram`), the assistant's Telegram account (`telegram-account`), the interface's command bar and
chat (`POST /api/command`, channel `local-ui`), the voice (`voice-app`) and `run.py say` (`cli`). A message
seen before is dropped (table `inbound_message`, kept 14 days), so a restart never answers twice.

The router handles slash commands (`/status`, `/model`, `/pause`, ... see [employees.md](employees.md)),
`@member` and "ask <name>" routing, approval replies, and workspace inference: a message naming a workspace
sets it, an ambiguous workspace-specific request gets a one-line question instead of a job.

## The team and job engine

- **Roster.** Six members, fixed order (`domain/team/members.py`): the Chief of Staff (`chief`), Mona the Personal
  Assistant, the CTO, the QA Manager, the Social Media & Content Manager and the Video Editor. Each has its
  own brief, persona, tool belt and allowed workspaces. See [employees.md](employees.md).
- **Jobs.** A job is a row in `team_job`: a JSON document (brief, steps, result, deadline, attempt) plus
  indexed member, status, priority and project columns.
  Statuses: `created`, `assigned`, `planning`, `in_progress`, `waiting_input`, `waiting_approval`,
  `under_review`, `completed`, `failed`, `cancelled`, `paused`. Priorities: `low`, `normal`, `high`,
  `urgent`. A job may carry a deadline, `depends_on` job ids (cycles are refused) and an expected output.
- **Workers.** Two workers per member (`WORKERS_PER_MEMBER = 2`), so members work in parallel.
- **Controls.** Pause, resume, cancel and retry from the Task Manager, the API or Telegram. Pause and cancel
  take effect between agent steps; a tool already running finishes first.
- **Restart recovery.** At start, queued jobs go back in the queue; a job that was running is marked
  "interrupted by a restart" and retried as a new linked attempt (`retry_of`), at most
  `[team] auto_retry_attempts` times (default 1). Jobs parked on an approval or input stay parked.
- **The agent loop** (`app/agent/loop.py`): model call → tool calls through the executor → repeat, up to
  `[model] max_steps` (30). Around it:
  - **Context fit:** each prompt is fitted to `working_tokens - reserve_tokens` (or a smaller model limit);
    long tool results are cut to `result_cap_chars`.
  - **Conversation:** the owner's conversation with each member is stored (`conversation_message`) and the
    newest messages go before each request; older ones fold into a rolling summary.
  - **Memory:** `memory.remember` / `memory.recall` per workspace, ranked by relevance (SQLite FTS5).
  - **Complexity routing:** each request is sized 1–4 from its words (no model call). Level 1 tries the
    `task:quick` list first; level 4 is asked for a short plan before acting.
  - **Claim check:** a reply that says it did something no tool did gets one correction
    (`[team] verify_claims`).
  - **Answer check:** a substantial top-level answer is read by an independent model from the `task:verify`
    list (never the model that wrote it) and gets at most one revision (`[team] verify_answers`).

## Scheduling, alarms and automations

- **Routine and alarms** (`trigger` table, `app/scheduling/`): daily, weekday, monthly or one-time items in
  the owner's time zone, delivered in the interface or on Telegram as text, a voice note or a call
  (`deliver`). Snooze and acknowledge work while an alarm rings; critical alarms escalate. Mona manages them
  with the `routine.*` tools; the Alarms page edits them.
- **Automations** (`automation`, `automation_run`, `app/scheduling/automations.py`): owner-defined schedules
  that each create a normal team job for one employee in one workspace, with the automation's instructions as
  the brief. Permissions, approvals, routing, budgets and logging apply as for any job. Each fire is recorded
  with its job and outcome. They do not fire while OFF (optionally caught up once on ON). The Chief of Staff and Mona can
  create one from a request with `automation.create`; the Automations page lists, edits, runs and shows
  history. A "Daily summary" and a "Weekly report" are seeded switched off.
- **Catch-up:** at start the scheduler reports what came due while the PC was off and re-raises what is still
  worth acting on.

## The AI gateway

All model calls go through `app/ai`. Details and how-to are in [providers.md](providers.md).

- **Registry** (`app/ai/registry.py`): providers, models and model lists in the `ai_provider`, `ai_model`
  and `ai_assignment` tables. Keys never touch the database or an API response; a provider only names its
  keyring entry.
- **Ladder** (`app/ai/ladder.py`): every call walks the member's list, read fresh (an edit applies to the
  next turn, no restart). Order: an active `/model` override first, then a preferred shared list (for
  example `task:quick`), then the member's list (or the `default` list if the member has none). A rung with
  no key is skipped; images go only to models that can see (the member's own, then `task:vision`); each
  call has the model's own timeout (default 300 s). The first rung that answers wins, and the reply notes
  which model answered and what was skipped. If every rung fails, the call raises with the reasons.
- **Health and breaker** (`app/ai/health.py`): a model that fails or times out 3 times in 15 minutes cools
  down for 10 minutes and is skipped while another rung can answer (`[model] breaker_*`). A member is never
  left with nothing: if every rung is cooling, the least recently failed one is tried.
  `GET /api/ai/provider-health` shows the state per provider.
- **Usage ledger** (`model_usage`): one row per attempt, including skips and failures, with member, job,
  model, tokens, latency, cost and outcome. Kept 90 days. Eval rows are labelled `eval:`.
- **Budgets** (`app/ai/budget.py`): asked before every paid rung; free models are never stopped.
- **Model test** (`app/ai/model_test.py`) and **switching** (`app/ai/switching.py`: overrides and list
  history).

## Voice

Talking has a process of its own (`entrypoints/talk`, started and kept alive by `service/voice_process.py`),
at a raised priority, so team work never makes it stutter. It holds the microphone, the wake word, the live
talk, the speaker and the camera, and speaks with the service over a private pipe (no port). It
listens for the wake word through the PC mic, transcribes short speech segments with Groq Whisper, and holds
the conversation with Gemini Live in the member's own voice and persona. A double clap also opens a
conversation. A voice failure is shown on the mic icon and the voice is started again; the service carries on. Full details:
[desktop-app.md](desktop-app.md).

**While he talks, the team waits** (`app/system/talking.py`, `common/workhold.py`, `[talking]` in the config).
A wake word, an open talk, a call, typing or a chat message closes one gate: heavy work (drawing frames,
ffmpeg), which runs in separate low-priority processes, is suspended; a member finishes the step
in hand (one tool call, one model answer, one platform of a post) and then waits. After 60 quiet seconds, or
"bye", everything goes on from where it stopped. "pause team" and "resume team" work at any time, by voice,
chat or Telegram. Nothing is ever killed: what has not paused after 5 seconds is named instead. Alarms,
reminders, backups and work he asks for in that same talk are never held (`service/team_round.py` holds the
team's own schedule). `GET/POST /api/talking` serves the Team chip in the top bar.

Other speech: spoken replies and voice notes use ElevenLabs first (each member has a voice in
`[voice.members]`) with NVIDIA Magpie as the fallback; Telegram voice messages are transcribed with NVIDIA
Parakeet/Whisper.

## Desktop app

`python run.py app` starts `aos.desktop`, a separate light process (no migrations, no service code) that
opens `http://127.0.0.1:8420` in a native pywebview window. It shows "Starting…" until the service answers,
allows one window at a time, and closing it leaves the service running. `python run.py app --install` adds
Startup, Desktop and Start menu shortcuts. See [deployment.md](deployment.md).

## Telegram

- **Bot** (`adapters/channel/telegram_channel.py`, python-telegram-bot, long polling): token in the keyring
  as `telegram_token`, chat id in `[telegram] chat_id`. Registers the command menu, shows approval cards with
  Approve / Decline / Request changes buttons, sends voice notes, and folds messages beyond
  `max_per_minute` into a digest (critical alarms and approvals are never held).
- **The assistant's own account** (`telegram_account*.py`): a Telegram user account signed in once with
  `python run.py telegram-login`. With `[telegram] sender = "account"` (the default) approvals, escalation
  reminders and important messages come from this account. A user account cannot show buttons, so the owner
  replies `yes <id>`, `no <id>` or `changes <id>: ...`; the account reads that one private chat every 15 s,
  only while an approval is waiting. Any other text there goes to the intake. The bot stays the fallback.
- **Caller** (`telegram_caller.py`, kurigram + py-tgcalls, imported only when needed): real Telegram calls
  to the one configured `call_target`, connected per call. Limits: 6 an hour, 30 a day, 30 s ring; a missed
  or declined call becomes a voice note and one retry after 5 minutes. Used by reminders with
  `deliver=call`, by escalation and by the `telegram.call_owner` tool ("call me").

## Event and activity log

- **Event bus** (`app/events/bus.py`): every emitter calls `emit`; the event is written to `event_log`
  first, then fanned out to live subscribers. Emitting never raises. Types include `agent.*`, `task.*`
  (created, assigned, started, progress, completed, failed, paused, resumed, cancelled, retried),
  `approval.*` (requested, approved, rejected, refused_changed), `system.*`, `alarm.*`, `automation.fired`,
  `meeting.*`, `notify.*` (voice, call, escalation), `command.received`, `tool.ran` and `qa.result`.
  `voice.state` is transient: streamed, never stored. Events are kept 30 days.
- **Live stream:** `GET /api/events/stream` (server-sent events; reconnect with `Last-Event-ID` to replay
  what was missed) and `GET /api/events` for history.
- **Activity log:** `GET /api/activity` and `/api/activity/job/{id}` build, on request, one lifecycle per
  top-level job: the command, the job, the jobs it handed out, their model calls (from `model_usage`), tool
  runs, QA verdicts and approvals. Nothing extra is stored. The Activity page shows it.
- **Audit records:** `action_record` (every tool action and refusal) and the owner `event` table are
  append-only: database triggers refuse updates and deletes.

## The interface

FastAPI (`entrypoints/api/app.py`) serves the JSON API under `/api/...` and the React build at `/`. Pages:
Command Center, Virtual Office (3D), Projects and workspace pages, Task Manager, Team, Approvals, Activity,
AI Control Center (providers, models, employee lists, budgets, usage, evaluations, feedback, voice,
capabilities), Reports, Alarms, Automations, Development Center, Content Studio, Business Social, Creator,
Calendar, Notifications, Settings. Every change request (`POST`/`DELETE`) is refused unless its Host and Origin are the
service itself, so another website cannot drive the API.

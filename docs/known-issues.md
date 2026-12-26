# Known issues

State on 2026-12-06. Sources: the specs' status and notes in `_bmad-output/implementation-artifacts/`,
`deferred-work.md` in the same folder, and the PRD validation report
(`_bmad-output/planning-artifacts/prd-v1-validation-2026-12-06.md`). Items already fixed since those notes
were written are left out.

## Blocked on the owner

| Item | What is missing | Effect today |
|---|---|---|
| **Social accounts** | No account is connected. GHUMR (YouTube, Facebook, Instagram) and Explore The Unmapped (same three) are registered but not connected; GHUMR Bazaar has none; Railzy has no marketing brand. Needs the Meta app and tokens (`meta_token_<workspace>`), a YouTube OAuth client (`youtube_client_id`, `youtube_client_secret`, `youtube_refresh_token_<workspace>`) and the page and account ids in `[[marketing.brands]]`. | Nothing can be published. The exact-post approval has not been tried on a real post. Publishing for Explore The Unmapped would also need a personal brand and publisher. |
| **Paid credits** | OpenAI, OpenRouter and Moonshot are registered with no credits. No Anthropic key is stored. NVIDIA runs on trial credits. | The team runs on free models only (NVIDIA, Groq, Cloudflare). Claude Opus 5.5 is unusable, and so is the global `[model]` fallback, which is Claude. Paid services are never switched on without the owner's approval. |
| **Images** | No AI image generation provider: the OpenAI image and fal models were retired on 2026-11-29, NVIDIA offers none, NVIDIA Cosmos AI video returns 404 for the key, avatar animation needs a local GPU, voice cloning needs a request to NVIDIA. Nothing in the system generates employee portraits. | Static posts and template videos are made from real product photos (Pillow and ffmpeg), labelled as templates. In the office Mona shows initials until a picture exists; replacement portraits for Zoya were still being generated outside the system (human-team spec). |
| WhatsApp channel | WhatsApp Business API verification, a second number and approved templates (backlog). | Not built. |
| Owner decisions on ON/OFF | Skip held scheduler firings on ON, or catch them up (current)? Hold team job results and approval asks while OFF? Persist held messages? | See [permissions.md](permissions.md#onoff-switch). |
| Telegram bot | The account-messaging spec keeps the bot as the fallback, because the PRD requires it. Removing it needs the owner's confirmation. | Both stay. |
| No remote quit (by design, 2026-12-08) | Quit stops the service, and Telegram runs inside the service, so nothing could start it again from the phone. | Quit only from the PC: the app's owner menu or the voice there. Telegram has no quit command, and the voice on a Telegram call refuses and points to the app. After a quit the PC is off until the app is opened or the next login ([deployment.md](deployment.md#quit-and-start-again)). |

## Work in progress (specs not closed)

| Spec | State |
|---|---|
| Budgets | Built (migration 0031, gate in the ladder, `/api/ai/budgets`, Budgets tab). Implementation notes and live verification not recorded yet. |
| Automations | Built overnight on 2026-12-06: migration 0032, `/api/automations`, the scheduler side, `automation.create` for the Chief of Staff and Mona, and the Automations page (`/automations`: list, form, history drawer). The built-in "Daily summary" (21:00) and "Weekly report" (Sunday 19:00) are seeded switched off. Implementation notes and live verification not recorded yet. |
| Important escalation | Built (migration 0030). No interface button to flag a job; use the API or `team.important`. |
| Telegram account messaging | Built. The live test (an approval sent from the account, and "call me") is still to be done. |
| Telegram voice and calls | Built. The calls spec says the caller had not been run against the real libraries; the later account-messaging spec records a live call the owner heard. |
| Context manager, memory retrieval | Built and live (DB at 0023). Before closing: re-run the changed and failed eval cases (last full run 30/36, mostly time limits). |
| Workforce controls | Draft only, not built: employee on/off and reassignment, the full employee status list, honest task statuses ("awaiting external service", "verified") and an enforced QA step. |
| Website intelligence | Live; a live audit by the CTO is still to try. |
| Hands-free voice, voice in app, Mona | Not yet tried with the real mic and speaker by the owner (including the double clap). In one live reply Mona did not say "sir". |

## Gaps against the organisation PRD

From the validation report, still open:

- **§3.3 Employees:** no department field, no on/off switch, no reassignment, incomplete status list.
- **§4.2–4.3 Models:** no usage limits, provider priority or rate limits; no error history per model.
- **§5.2 / §5.7 Tasks:** no required capabilities, selected model or verification result on a task; no
  "awaiting external service" or "verified" status; priority names differ from the PRD.
- **§5.6 Queue:** no general retry limit and no list of permanently failed jobs.
- **§7.2 / AC-12 Publishing and QA:** the Chief of Staff and QA review before the owner's approval is asked for in the
  briefs, not enforced.
- **§8.4 Creative assets:** no version history.
- **§10.3 Scheduled reports:** now seeded as automations, switched off by default.
- **§11.3 Startup checks:** providers are not actively tested at start.
- **§14 Permissions:** no recorded standing grants for defined workflows.
- **§15.3 Knowledge:** memory entries cannot be edited; no change history.
- **§16.1 Backups:** a restore drill exists but no restore command (see
  [backup-and-recovery.md](backup-and-recovery.md)).
- **AC-23 Office:** no Reviewing, Paused or Error states.

The report also listed items that may not be needed. In the working tree on 2026-12-06 (uncommitted) the
dead `ComingNext`/`BUILT` page code, the test-only endpoints (`/api/approve/{id}`, `/api/deny/{id}`,
`/api/state`, `/api/models`, `/api/reload`), `Level.may_be_granted_in_advance`, the unused avatar files and
the stray root files are already gone (the stray files were moved to `backups/removed-2026-12-06/`). Still
present and waiting on the owner's decision: two task systems (owner to-dos at `/api/owner-tasks` and team
jobs), the commute briefing, the "modes", and the finance, goals, decisions and experiments reports.

## Deferred work

### AI gateway and models

- **Honesty about the running model:** the Chief of Staff once answered "built by researchers at Anthropic" while
  running on NVIDIA. Short replies are not answer-checked. The briefing should name the model that answered,
  or members should say they do not know.
- **Cloudflare Workers AI** rejects some real job requests with HTTP 400 ("oneOf … required properties
  'prompt'"), probably content-block lists or tool-result messages. Normalise messages for it or drop it from
  `task:quick`.
- **Groq free tier** rate-limits long team prompts (tokens per minute). A slimmer prompt for level-1 turns
  would help.
- **First-start seed** gives every member an NVIDIA-only list, so a fresh install with only an Anthropic key
  fails every turn ("no model key is stored yet") instead of using the global model. Needs a decision.
- **Mixed-provider fallback** mid tool-loop (OpenAI-compatible to Anthropic) may be rejected by Claude because
  the history was built by the other provider. Unverified.
- **Slow fallback:** each rung keeps its adapter's own retries (3 s and 10 s waits) before the next model is
  tried.
- **Tokens spent by a failed attempt** are recorded as 0 tokens and $0.
- **`model_usage` queries** have no composite index, and the office "ready" check scans every member's list on
  each 2 s poll. The office "model ready" light still reflects only the global model.

### Team and jobs

- **Pause and cancel act between steps only:** a long tool keeps running (for example a dev server started
  with `repo.run`, 15-minute limit). QA once started a never-ending `dev:test` script on the Bazaar repo while
  only asked to list files. Needs a cancellable tool runner and a deny-list or timeout for server scripts.
- **QA cannot run Python checks:** `repo.run` accepts only `package.json` scripts, so pytest and ruff (this
  repo) are out of reach.
- **Refused file reads loop:** a member refused by the division guard keeps trying other paths until its
  30-step limit.
- **Job storage:** each agent step rewrites the whole job document (up to about 60 kB) under the team lock,
  and every job save adds a read and up to three event writes inside the lock. Fine at today's volume.
- **Marketing autopilot** marks the day as run before assigning, so a failed assign skips the day; it follows
  `posts_per_day` and `video_days`, not the saved plan items.

### Workspaces

- Within the business side, repo, file and marketing tools are not scoped by workspace: a GHUMR job can still
  read the Bazaar repository and brand assets. (Business versus personal is enforced.)
- Workspace fields (site, repo, brand, summary) and memory text cannot be edited in the interface; repo and
  brand keys are not checked against `config.toml` at start.
- Owner authorisation for a business member to read personal memory for one job is not built.

### Interface

- Calendar plan and deadline scans are capped and only flagged `truncated`.
- The Reports KPI is "QA jobs completed", not a QA pass rate (QA jobs do not record verdicts as data yet).
- Design gaps: the owner chip should read "Owner / Business Head"; the command bar placeholder; live text for
  the office rail labels; the 13-page screenshot set and difference list were not produced.
- Not checked in a real browser: the office frame rate on integrated graphics, the waiting, completed and
  error poses, the 3D click-to-panel, the animations-off pixel diff and frame-rate sampling.
- Live checks not run: the Telegram command menu and Request changes button in the owner's chat, conversation
  history surviving a live restart, the new titles in the team and overview APIs.

### Service and tests

- Check on a real Windows shutdown or logoff whether the clean-stop handler runs under the hidden startup
  loop. If not, the next start says it started after the computer was off.
- The "no duplicate Telegram cards" spec's manual restart check (one parked job, only the start notice on
  Telegram) is not recorded.
- Missing test: a host-level test that `ServiceHost.run` emits `system.started`/`system.stopped` and closes
  the bus before the interface.

## Found while writing these docs

- **CI naming step is broken:** `.github/workflows/ci.yml` reads `agent_name` from `config.example.toml`, but
  the name moved to `AOS_AGENT_NAME` in `.env`, so that key no longer exists and the step fails. The pytest
  test `tests/unit/test_naming_rule.py` already enforces the rule.
- **`python run.py say ...` starts the service** instead of sending a message: `run.py` routes only `eval`,
  `telegram-login` and `app`. Use `python -m aos.entrypoints.cli say ...` (see
  [deployment.md](deployment.md#runpy-commands)).
- **`python run.py eval --models A,B` without the word `bench`** fails with an IndexError instead of printing
  the usage line.
- **`run.py --backup`, `--restore-drill`, `eval` and `--set-secret` run pending migrations first.** Easy to
  miss before a migration; see [backup-and-recovery.md](backup-and-recovery.md).
- **`docs/MORNING-SETUP.md` is out of date:** it calls the Anthropic key required; the working setup is
  NVIDIA plus Groq and Cloudflare.

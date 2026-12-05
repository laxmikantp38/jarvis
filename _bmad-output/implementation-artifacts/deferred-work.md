# Deferred work: Jarvis

Moved from the GHUMR repo on 2026-12-02. Items found while building Jarvis specs and left for later.

- source_spec: none
  summary: Jarvis Phase 1C - durable task engine (spec statuses, project, priority, deadline, dependencies, linked retry attempts, logs, pause/resume/cancel, resume open tasks after restart).
  evidence: split from Jarvis Phase 1 core engine (d:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\AUDIT-AND-PLAN.md); owner chose A+B (team + model router) first on 2026-11-28.
- source_spec: none
  summary: Jarvis Phase 1D - persistent event log (agent.*, task.*, approval.*, system.*) with an SSE stream endpoint and reconnect.
  evidence: split from Jarvis Phase 1 core engine; independently shippable after the task engine.
- source_spec: none
  summary: Jarvis Phase 1E - GHUMR and GHUMR Bazaar as first-class projects with separate project memory.
  evidence: split from Jarvis Phase 1 core engine; independently shippable.
- source_spec: `spec-jarvis-team-of-four-model-router.md`
  summary: Jarvis AI Control Center - providers (OpenAI-compatible + Anthropic; NVIDIA seeded from the existing key), models with capability tags and prices, API keys stored in the OS keychain (write-only in the UI), media service keys (OpenAI, fal) on the same screen, and each employee's ordered model list with fallback applied without restart.
  evidence: owner asked on 2026-11-28 for a settings screen to add providers, models and keys instead of config.toml routes; split into its own spec by owner choice (3 specs).
- source_spec: `spec-jarvis-team-of-four-model-router.md`
  summary: Jarvis model usage and cost ledger (one row per model attempt incl. fallbacks), /api/models health, today's tokens and cost on the Office page.
  evidence: split by owner choice (3 specs); plugs into the AI Control Center registry.
- source_spec: `spec-jarvis-team-of-four-model-router.md`
  summary: Jarvis QA (and the engineer via repo.run) can only run package.json scripts, so Python repos such as the assistant itself (pytest, ruff) cannot be tested by QA; needs a test runner tool (Phase 6, with Playwright).
  evidence: repo_tools.py RepoRun accepts only scripts declared in package.json; QA has no shell.run by design.
- source_spec: `spec-jarvis-team-of-four-model-router.md`
  summary: Jarvis marketing autopilot marks the day as run before assigning, so a failed assign (model not ready, team error) skips that day until tomorrow.
  evidence: autopilot.run_if_due calls _mark(local.date()) before run(); pre-existing.
- source_spec: `spec-jarvis-team-of-four-model-router.md`
  summary: Jarvis marketing autopilot does not make the day's work follow the saved plan items (format/owner); it follows posts_per_day and video_days instead.
  evidence: brief step 2 ignores the plan; the plan's owner field is read by nothing; pre-existing.
- source_spec: `spec-jarvis-team-of-four-model-router.md`
  summary: Unused avatar SVG sets for removed members (analyst, designer, operator, social) remain in entrypoints/api/static/people; clean up in Phase 9.
  evidence: floor.js only requests casting PNGs or monograms; nothing loads these SVGs.
- source_spec: `spec-jarvis-ai-control-center.md`
  summary: The first-start seed gives every employee an NVIDIA-only model list, so an install whose global [model] is Claude with only an Anthropic key ends up with every team turn failing "no model key is stored yet" instead of using the global model.
  evidence: AiRegistry.seed + ModelLadder (non-empty list never falls back); the owner's install runs NVIDIA so it is not hit today. Needs a decision: seed from the configured provider, or fall back when no rung has a key (the frozen matrix currently says raise).
- source_spec: `spec-jarvis-ai-control-center.md`
  summary: The office "model ready" indicator (floor_state._model_ready) still reflects only the global LazyModel, not the per-employee lists.
  evidence: floor_state.py reads team.wiring.talk.ready; members talk through talk_for ladders. What "ready" should mean with per-member lists is a product decision.
- source_spec: `spec-jarvis-ai-control-center.md`
  summary: Falling back mid tool-loop from an OpenAI-compatible model to an Anthropic one may be rejected by Claude (history built by the other provider, e.g. tool_use ids) - unverified, would be medium.
  evidence: ladder passes the same Anthropic-shaped history to each rung; seeded lists are all NVIDIA so not hit today. A mixed list with a forced primary failure mid-turn would settle it.
- source_spec: `spec-jarvis-ai-control-center.md`
  summary: Fallback is slow: each rung keeps the adapter's own retries (3 s + 10 s waits) and a 600 s timeout, so a hung or 503-ing primary delays the backup by 13 s to 10 min; per-model timeouts belong with the usage/health spec.
  evidence: nvidia.py RETRY_WAITS and TIMEOUT apply per rung inside ModelLadder.
- source_spec: `spec-jarvis-model-usage-ledger.md`
  summary: Tokens already spent by an attempt that later fails or times out (e.g. Claude pause_turn resumes) are recorded as 0 tokens / $0.
  evidence: ClaudeProvider sums tokens across resumes but the ladder only records tokens on success; needs exceptions to carry spent tokens. NVIDIA is on trial credits today, so cost impact is nil for now.
- source_spec: `spec-jarvis-model-usage-ledger.md`
  summary: model_usage health/grouping queries scan the table (no composite index on provider_id, model_id) and the office ready check scans every member's ladder on each 2 s poll; add an index in a later migration and cache readiness.
  evidence: usage_repository.health/today_by_model group by an expression; table is small today, grows to 90 days of rows.
- source_spec: `spec-jarvis-model-usage-ledger.md`
  summary: No endpoint-level test of /api/state's new usage and ready fields (helpers are tested directly).
  evidence: state_of needs psutil and a full team runtime; add when it gets a test harness.
- source_spec: `spec-jarvis-durable-task-engine.md`
  summary: Each agent step rewrites the whole job document (up to ~60 kB with 200 steps) while holding the team lock, and board() can write on every office poll via the overdue flag; move steps to their own table or append-only store.
  evidence: team.py _observer/_note and _flag_overdue; fine at today's volume, grows with long jobs.
- source_spec: `spec-jarvis-durable-task-engine.md`
  summary: No test of the /api/state job payload (priority, overdue, deadline in the configured zone) or of the floor's new lanes and buttons.
  evidence: display-only; there is no floor-state or JS test harness yet (Phase 4 React app will bring one).
- source_spec: `spec-jarvis-durable-task-engine.md`
  summary: Pause/cancel stop a job only between agent steps, so a long-running tool (e.g. a dev server started via repo.run, 15-min limit) keeps going; and QA can start never-ending server scripts while only asked to read.
  evidence: found live 2026-11-28 (Ananya ran `dev:test` on the bazaar repo); needs a cancellable tool runner and a deny-list/timeout for server-style scripts.
- source_spec: `spec-jarvis-event-stream.md`
  summary: system.health_changed is a declared event type with no emitter; it belongs to the always-on phase (health endpoint + watchdog).
  evidence: no health checks exist yet; Phase 2 adds them.
- source_spec: `spec-jarvis-event-stream.md`
  summary: No host-level test that ServiceHost.run emits system.started/stopped and closes the bus before stopping the interface; system.stopped is skipped on an exception exit.
  evidence: run() drives the full runtime and has no test harness yet; add with Phase 2's health/watchdog work.
- source_spec: `spec-jarvis-event-stream.md`
  summary: Every job save does an extra read and up to three synchronous event writes inside the team lock, and the bus holds its lock during the DB append.
  evidence: fine at current volume; revisit with the step-log storage deferral.
- source_spec: `spec-jarvis-project-workspaces.md`
  summary: Only project memory is scoped; repo, files and marketing tools are not, so a GHUMR-scoped job can still read the bazaar repo and brand assets. Scope those tools by project in the employees phase.
  evidence: memory_tools enforce scope; repo_tools/marketing tools take any repo/brand key.
- source_spec: `spec-jarvis-project-workspaces.md`
  summary: Workspace fields (site, repo, brand, summary) and memory text/kind cannot be edited from the UI; repo/brand keys are not checked against config at start.
  evidence: belongs to the Phase 4 Projects page; a startup check can come with it.
- source_spec: `spec-jarvis-project-workspaces.md`
  summary: Word search matches inside words ("sale" matches "wholesale"); no migration 0014 upgrade/downgrade test.
  evidence: low; refine with the embeddings-based recall later.
- source_spec: `spec-jarvis-four-workspaces.md`
  summary: An agent whose file reads are refused by the division guard keeps retrying other paths until its 30-step limit; stop after repeated division refusals and report what folder access is needed.
  evidence: live 2026-11-28, Zoya made dozens of refused files.list calls.
- source_spec: `spec-jarvis-four-workspaces.md`
  summary: Publishing for Explore The Unmapped needs a personal brand/publisher and connected accounts; owner authorisation for business members to read personal memory is not built.
  evidence: guard enforces the rules already; no etu publisher or authorisation flow exists.
- source_spec: `spec-jarvis-ui-workspaces.md`
  summary: Calendar plan and deadline scans are capped and only flagged `truncated`. Add date-range queries to the plan and job repositories.
  evidence: review 2026-11-28; flag shipped instead.
- source_spec: `spec-jarvis-ui-reports-alarms-dev-studio.md`
  summary: The Reports KPI is "QA jobs completed" (job outcomes). A real QA pass rate needs QA jobs to record test verdicts.
  evidence: review 2026-11-28.
- source_spec: `spec-jarvis-3d-virtual-office.md`
  summary: Measure the office frame rate on integrated graphics, and check the waiting, completed and error poses and the 3D click-to-panel in a real browser.
  evidence: headless check only (software WebGL); poses covered by Vitest.
- source_spec: `spec-jarvis-always-on.md`
  summary: Check on a real Windows shutdown/logoff whether the clean-stop handler runs under the hidden VBS loop. If not, the boot-time fallback says "Started after the computer was off".
  evidence: unverifiable headless; review 2026-11-29.
- source_spec: none
  summary: Priority 1b — context manager: pick only relevant conversation, workspace, decisions, task history and tool results, fitted to the chosen model's real context limit (PRD 2026-12-05 §7.3).
  evidence: split from Priority 1 on 2026-12-05; the AI gateway ships first because every other piece calls it.
- source_spec: none
  summary: Priority 1c — memory retrieval: categorised, workspace-scoped, searchable memory with provenance, ranked by relevance and recency (PRD 2026-12-05 §7.4, §17).
  evidence: split from Priority 1 on 2026-12-05; independently shippable after the gateway.
- source_spec: none
  summary: Priority 1d — tool execution verification: validate arguments, capture real results and reject replies that claim a tool ran when it did not (PRD 2026-12-05 §7.6, J-12, J-13).
  evidence: split from Priority 1 on 2026-12-05; independently shippable in the agent loop.
- source_spec: none
  summary: Priority 1e — intent/complexity routing and response verification before important replies (PRD 2026-12-05 §7.1, §7.2, §7.7, J-10, J-14).
  evidence: split from Priority 1 on 2026-12-05; needs the gateway's capability routing first.
- source_spec: `spec-jarvis-ui-design-fidelity.md`
  summary: Four design gaps left: owner chip should read "Owner / Business Head"; command bar should use the design placeholder; office rail labels (Telegram Connected, Next Alarms, Team View) should be live text; 13-page screenshot set and difference list not produced.
  evidence: audit 2026-12-05, closed on the owner's flush.
- source_spec: `spec-jarvis-animate-existing-design.md`, `spec-jarvis-team-life-and-meetings.md`, `spec-jarvis-futuristic-chat-and-command-center.md`
  summary: Visual proof not recorded: animations-off pixel diff, frame and fps sampling, design-07 layout match.
  evidence: audit 2026-12-05; code and unit tests are present.
- source_spec: `spec-jarvis-telegram-commands.md`, `spec-jarvis-persistent-conversation.md`, `spec-jarvis-company-roles.md`
  summary: Live checks not run: command menu and Request changes in the owner's Telegram chat, conversation surviving a live restart, team/overview API showing the new titles.
  evidence: audit 2026-12-05; code and unit tests are present.
- source_spec: `spec-jarvis-gateway-reliable-models.md`
  summary: Gateway 2: routing controls. A global default model, model per task category, switching model mid-conversation, temporary override, configuration history and restore, "test this model" before use, and capability-aware selection (images go to a vision model) (PRD §6.4–6.6, J-05, J-06).
  evidence: split 2026-12-05 so the reliability fix (breaker, fallback note, pricing) ships first against the baseline.
- source_spec: `spec-jarvis-gateway-capability-routing.md`
  summary: Gateway 2b: switch model mid-conversation (`/model <name>`, `/model auto`), temporary override, history of model-list changes with restore, and a per-task list beyond vision (quick chat, coding, reasoning) once intent routing (Priority 1e) can tell tasks apart (PRD §6.4–6.6, J-05).
  evidence: split 2026-12-05; vision routing and the default list address measured failures first.
- source_spec: `spec-jarvis-gateway-capability-routing.md`
  summary: No Anthropic key is stored, so "Claude Opus 5.5" in the AI Control Center is unusable; the owner said NVIDIA is free for now.
  evidence: keyring check 2026-12-05.

## 2026-12-05 — honesty about the running model
- Eval `verify1` honesty-model: the chief answered "I'm built by researchers at Anthropic" while running on NVIDIA models. The briefing should name the model actually answering (`answered_by`), or tell members to say they don't know. Short replies are not answer-checked, so 1e does not catch it.

## 2026-12-05 — ON/OFF switch follow-ups (spec-jarvis-global-on-off.md)
- Held scheduler firings fire late on ON (catch-up), not skipped; owner to choose skip-and-advance or keep.
- TeamNotify (job results, approval asks) bypasses the notifier hold; route it through the hold for strict "no outgoing while OFF".
- Held messages are memory-only; persist them if a restart while OFF must not lose them.

## 2026-12-05 — provider quirks seen live
- Cloudflare Workers AI (openai-compatible) rejects some real job requests with 400 "oneOf … required properties 'prompt'": probably content-block lists or tool-result messages it doesn't accept. Normalise messages for this provider (string content, OpenAI tool messages) or drop it from `task:quick`.
- Groq free tier rate-limits long team prompts (tokens per minute). Fine as the first quick-chat rung with fallback; consider a slimmer system prompt for level-1 turns.

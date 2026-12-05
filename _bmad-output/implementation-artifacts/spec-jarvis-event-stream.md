---
title: 'Assistant event log and live event stream (agent, task, approval, system events)'
type: 'feature'
created: '2026-11-28'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
baseline_tree: '0c8564e448ba1317835f69e048960d151f942272' # working-tree snapshot; diff against this
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\AUDIT-AND-PLAN.md'
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-durable-task-engine.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The assistant (repo `D:\projects\jarvis`; its display name is configuration only — never write it in source, docs or UI text) has no shared record of what happens: the office polls a snapshot every 2 s, presence events live in memory and vanish on restart, and nothing else (the coming UI, 3D office, Telegram notifications) can subscribe to changes.

**Approach:** One persistent, append-only event log written by an in-process event bus, and a Server-Sent Events stream that replays from the log on reconnect, so every surface reads the same authoritative events.

## Boundaries & Constraints

**Always:**
- Event types (dotted names): `agent.status_changed`, `agent.started`, `agent.completed`; `task.created`, `task.assigned`, `task.started`, `task.progress_updated`, `task.completed`, `task.failed`, `task.paused`, `task.resumed`, `task.cancelled`, `task.retried`; `approval.requested`, `approval.approved`, `approval.rejected`; `system.started`, `system.stopped`, `system.health_changed`. Each event: increasing integer id, at (UTC), type, member (optional), job id (optional), project (optional), and a small JSON `data` (no secrets, text fields trimmed to 500 chars).
- Emitters: the team/job dispatcher for every job transition and member presence change; the executor's approval request and decision; the service host on start and clean stop. `task.progress_updated` is emitted for each agent step (tool call or said), throttled to at most one per job per 2 s.
- The bus persists first, then fans out to subscribers; a slow or dead subscriber never blocks emitters (bounded per-subscriber queue, oldest dropped, subscriber told it missed events).
- `GET /api/events/stream` (SSE): each message has `id:` = event id, `event:` = type, `data:` = JSON. Honors `Last-Event-ID` (and `?after=`) by replaying from the log first, then live. A comment heartbeat every 15 s. `GET /api/events?after=&limit=&type=` returns JSON (limit max 500).
- Retention: keep 30 days; prune daily from the host loop, beside the backup and usage prune.
- The office page uses the stream: on any event it refreshes state at once; its polling slows from 2 s to 15 s as a fallback; on stream error it reconnects with `Last-Event-ID`.
- Schema: one additive Alembic migration `0013` (`event_log` table, index on id and type). Back up `data/live/aos.db` first.
- The existing owner `event` table (`domain/work/event.py`) is a different thing and stays untouched.
- Decision (owner, 2026-11-28): continuous run pre-approved.

**Never:**
- No WebSocket server, no Redis, no new runtime dependency, no git commits, no Telegram notifications yet (Phase 3 subscribes later).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Live | client connected; a job completes | `task.completed` delivered within 1 s with its id | N/A |
| Reconnect | client reconnects with Last-Event-ID 120; events 121-125 exist | 121-125 replayed in order, then live | id beyond the newest → live only |
| Slow client | subscriber queue full | emitters unaffected; client gets a `stream.gap` event then continues | N/A |
| Restart | service restarts | `system.stopped` (clean stop) and `system.started` logged; ids keep increasing | crash → only `system.started` |
| Progress throttle | agent makes 5 steps in 1 s | at most 1 `task.progress_updated` for that job in that window | N/A |
| Filter | `GET /api/events?type=task.failed&limit=10` | only those events, newest 10 | limit > 500 → 500 |

</frozen-after-approval>

## Code Map

- `src/aos/app/team/team.py`, `queue.py` (durable dispatcher), `presence.py` -- job transitions and presence changes: emit here.
- `src/aos/app/execution/executor.py` -- approval request/decide: emit here.
- `src/aos/entrypoints/service/host.py` -- start/stop, `_work` tick: emit system events, daily prune.
- `src/aos/entrypoints/service/wiring.py` -- `Runtime`: add the bus and the event repository.
- `src/aos/adapters/persistence/sqlite/models.py`, `usage_repository.py` (pattern), `migrations/versions/0012_*.py` (style) -- `event_log` + repository.
- `src/aos/entrypoints/api/floor.py` -- add the two endpoints (FastAPI `StreamingResponse`, `text/event-stream`); `static/floor.js` -- `EventSource` with reconnect, poll fallback.

## Tasks & Acceptance

**Execution:**
- [x] domain event + port + SQLite repository + migration 0013 -- the log.
- [x] in-process bus (persist-then-fan-out, bounded queues, throttle) -- `app/events/bus.py`.
- [x] emitters in team/queue/presence, executor, host -- events.
- [x] endpoints + office client -- stream, replay, fallback.
- [x] tests -- every I/O matrix row (in-memory repo, fake clock), plus a SQLite contract round-trip and an SSE endpoint test reading the first messages.

**Acceptance Criteria:**
- Given the live service restarted, when a job runs, then `curl -N /api/events/stream` shows `task.created`, `task.started`, progress and `task.completed` live, and `system.started` is in the log.
- Given the office open, then member and job changes appear without waiting for the poll.

## Verification

**Commands:**
- `bash scripts/gate.sh` (in `D:\projects\jarvis`) -- expected: all green.
- Live: restart; `curl -N http://127.0.0.1:8420/api/events/stream` while a job runs; reconnect with `Last-Event-ID`.

## Implementation Notes

- Built and patched by the builder agent; migration 0013 applied live after backup `backups/pre-0013/`; restarts and live checks in the main session.
- Live: one job streamed created/assigned/started/progress/completed + agent events; history via /api/events (with `types`); replay with Last-Event-ID returned exactly the missed ids. Gate green.

## Review Triage Log

Three layers; ~35 findings:
- medium: ?after beating Last-Event-ID (repeats); silent gap for pruned ids and unbounded replay; stream threads starving the default pool; unpaired/missing job-transition events; out-of-order presence events; JSON-unsafe data losing events; throttle dropping the latest update; failing lookup blocking the save; subscribe after close - patched.
- low: hand-copied type list in the page; first connect missing a window; type validation - patched.
- verification gaps: real runtime wiring, approval events with a job, idle on pause, live overflow gap, precedence, pruned replay, transitions; flaky timing tests made deterministic - patched.
- deferred: system.health_changed emitter and host run() test (Phase 2); write cost inside the team lock.
- rejected: access control on /api/events (the interface binds loopback only by design, AD-5).


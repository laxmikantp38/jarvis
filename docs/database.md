# Database

## Where it is

- One SQLite file per environment: `data/<env>/aos.db`, where `<env>` is `dev` or `live`
  (`src/aos/common/paths.py`). Dev and live never share a file, so a dev run cannot touch real data.
- The environment comes from `--env`, then `AOS_ENVIRONMENT`, then `environment` in `config.toml`
  (default `dev`).
- Pragmas on every connection (`adapters/persistence/sqlite/engine.py`): `journal_mode=WAL`,
  `synchronous=NORMAL`, `foreign_keys=ON`. Because of WAL, the live folder also holds `aos.db-wal` and
  `aos.db-shm` while the service runs. Never copy `aos.db` alone while the service is running; use the
  backup command (see [backup-and-recovery.md](backup-and-recovery.md)).
- Next to the database in `data/<env>/`: `instance.lock` (single-instance lock), `state/` (heartbeat, run
  marker, `system.json` for the ON/OFF switch), `eval/` (saved eval runs), `marketing/`, `media/` and
  `screens/`.
- Times are stored in UTC and shown in `timezone` from `config.toml` (default `Asia/Kolkata`).
- Money in the owner's finance tables is stored as integer paise. Model costs in `model_usage` are USD.

## Migrations

Alembic, with `script_location = migrations` (`alembic.ini`). `migrations/env.py` takes the database URL
from the running configuration, so a migration always applies to the active environment
(`AOS_DATABASE_OVERRIDE` points it at another file; the tests use this). Batch mode is on, because SQLite
cannot alter a column in place.

**When migrations run:** every `python run.py ...` command that goes through setup runs
`alembic upgrade head` before doing anything else. That includes starting the service, `eval`,
`--backup`, `--set-secret` and `telegram-login`. Only `run.py app`, `--check`, `--register-startup`,
`--install-autostart` and `--remove-autostart` skip it. So **take the manual backup before you run any
`run.py` command after pulling new migration files** (see
[backup-and-recovery.md](backup-and-recovery.md#manual-backup-before-a-migration)). A failed migration
stops the start with "Schema migration failed; nothing was changed."

All migrations are forward-only and additive: they add tables, columns, indexes or seed rows where absent,
and never delete owner data.

| File | Purpose |
|---|---|
| `0001_trigger_table.py` | The scheduled routine (`trigger`). |
| `0002_footage_and_checks.py` | Footage reserve and the daily-check ledger. |
| `0003_work_and_memory.py` | Projects, tasks, the append-only owner `event` table and user memory (`user_fact`). |
| `0004_money_and_goals.py` | Revenue, expenses (integer paise) and the goal tree. |
| `0005_approvals_and_actions.py` | `approval_request` and the append-only `action_record` audit log. |
| `0006_contained_content.py` | A column on actions recording content that tried to give instructions. |
| `0007_decisions_and_experiments.py` | The decision journal and the experiment log. |
| `0008_content_pipeline.py` | Content items, per-platform copy and measured performance. |
| `0009_team_and_marketing.py` | The team job board (`team_job`) and marketing assets and plans (JSON documents). |
| `0010_ai_registry.py` | AI Control Center: providers, models and per-employee model lists (keys stay in the keyring). |
| `0011_model_usage.py` | The model usage ledger (`model_usage`) and a per-model timeout. |
| `0012_job_priority_project.py` | Indexed priority and project columns on `team_job` (durable task engine). |
| `0013_event_log.py` | The persistent event log behind the live event stream. |
| `0014_project_workspaces.py` | Workspace fields on `project` (site, repo, brand, summary) and `project_memory`. |
| `0015_workspaces_division_social.py` | Business/personal division, `social_account`, and the `content` project renamed to `etu`. |
| `0016_alarm_fields.py` | Alarm fields on `trigger`: one-time date, day of month, kind, channel, snooze, acknowledgement. |
| `0017_conversation.py` | The persistent conversation: messages and a rolling summary per member. |
| `0018_conversation_kind.py` | Structured conversation messages (text, approval, suggestions) with a JSON payload. |
| `0019_inbound_message.py` | Inbound messages already handled, so one update is never handled twice. |
| `0020_model_context_and_free.py` | A context limit per model; NVIDIA models priced as free where no price was set. |
| `0021_vision_model_and_lists.py` | `no_thinking` and last-test columns on models; the NVIDIA VL model and the `task:vision` list. |
| `0022_verify_list.py` | The shared `task:verify` list for the independent answer check. |
| `0023_memory_fts.py` | FTS5 index `project_memory_fts` over project memory, kept in step by triggers. |
| `0024_model_override_and_history.py` | Temporary model overrides (`model_override`) and model list history. |
| `0025_quick_list.py` | The shared `task:quick` list, tried first for simple requests. |
| `0026_reply_feedback.py` | The owner's ratings and corrections of replies. |
| `0027_event_parent_job.py` | `parent_job` on `event_log` and indexes, for the activity log. |
| `0028_personal_workspace.py` | The `personal` workspace and Mona's model list (copied from the Chief of Staff's). |
| `0029_trigger_deliver.py` | How a Telegram alarm is delivered: text, voice note or call. |
| `0030_escalation.py` | `escalation`: where each important approval or job stands in its reminders and calls. |
| `0031_budget.py` | `budget`: monthly USD limits per scope (global, provider, model, member, workspace). |
| `0032_automation.py` | Owner automations (`automation`) and the record of each run (`automation_run`). |

Check the current revision with `python run.py --check` ("schema migrated") or read
`select version_num from alembic_version`. On 2026-12-06 `backups/` holds pre-migration copies from
`pre-0010` to `pre-0030` (some numbers are missing; three were kept as `data/backups-pre-0012/`,
`data/backups-pre-0015/` and `data/backups-pre-0016/`). There is no `pre-0031` or `pre-0032` folder: 0031 and 0032 were written
overnight on 2026-12-06 and their specs are still in progress.

## Main tables

| Area | Tables | Notes |
|---|---|---|
| Team | `team_job` | One row per job: JSON document plus indexed member, status, priority, project. |
| Approvals and audit | `approval_request`, `action_record` | Approvals change state (pending, granted, refused, expired, used). Actions are append-only: triggers refuse update and delete. |
| AI gateway | `ai_provider`, `ai_model`, `ai_assignment`, `ai_assignment_history`, `model_override` | Lists are keyed by member key or a shared list key (`default`, `task:quick`, `task:vision`, `task:verify`). History keeps 50 versions per list. |
| Usage and money | `model_usage`, `budget` | One usage row per attempt (also skips and failures). Kept 90 days. |
| Events | `event_log`, `event` | `event_log` feeds the live stream and the activity log, kept 30 days. `event` is the owner's append-only event record. |
| Conversation | `conversation_message`, `conversation_summary`, `reply_feedback`, `inbound_message` | Inbound records kept 14 days. |
| Workspaces and memory | `project`, `project_memory`, `project_memory_fts`, `social_account`, `user_fact` | A project with a division is a workspace. Social accounts hold a keyring entry name, never a token. |
| Schedule | `trigger`, `automation`, `automation_run`, `escalation` | Alarms and briefings, owner automations and their runs, escalation steps. |
| Marketing and content | `marketing_asset`, `marketing_plan`, `content_item`, `content_copy`, `content_performance`, `footage_reserve`, `daily_check` | |
| Owner records | `task`, `goal`, `revenue_record`, `expense_record`, `decision`, `experiment` | |

## Retention and backups

| What | Kept | Where it is pruned |
|---|---|---|
| Daily database backup | 30 days | `ServiceHost._backup_if_due` and `run.py --backup` |
| `model_usage` rows | 90 days | host loop, once a day |
| `event_log` rows | 30 days | host loop, once a day |
| `inbound_message` rows | 14 days | at each start |
| Log files (`logs/<env>/`) | `[logging] keep_days` (30) | logging setup |
| Generated and received audio | `[voice] keep_days` (7) | voice adapters |

**Backup schedule:** the service writes one backup a day to `backups/<env>/aos-YYYY-MM-DD.db` the first
time the loop runs on a new (UTC) date, using SQLite's online backup API (safe while the service writes).
It never makes two for the same day; a failed backup is logged and retried on the next tick. Manual
backups and restore are in [backup-and-recovery.md](backup-and-recovery.md).

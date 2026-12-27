# Documentation

These documents cover the personal agent OS in this repository: what it is made of, how to run it, and
how to change it safely. They are for the owner and for developers. Every statement is based on the code
in `src/`, `run.py`, `config.example.toml`, `migrations/` and `frontend/`, and on the specs in
`_bmad-output/implementation-artifacts/` (their Implementation Notes and Verification sections record what
was built and checked). The state described is the state on **2026-12-06**.

## Naming used in these docs

- **The assistant** is the Chief of Staff of the virtual company (member key `chief`). Its display name is
  configuration only (the company's name: `company.toml`): `assistant-names.toml` (one name per system) or `ASSISTANT_NAME` in the git-ignored `.env`. The name is never
  written in source, UI text or these docs. Where a doc shows a name in a command or a file name, it is
  written as `<name>`.
- **Mona** is the owner's Personal Assistant, a separate team member (member key `assistant`). Do not confuse
  the member key `assistant` with "the assistant" above.
- **Specs** are the files `spec-<project>-<topic>.md` in `_bmad-output/implementation-artifacts/`. These docs
  refer to them by topic, for example "the budgets spec".
- **Secrets** are never shown. Only keyring entry names (for example `nvidia_api_key`) appear; their values
  live in the OS credential store under the service name `aos`.

## Index

| Document | What it covers |
|---|---|
| [architecture.md](architecture.md) | Layers, the service host, the team and job engine, the AI gateway, voice, desktop app, Telegram, the event and activity log |
| [database.md](database.md) | SQLite file, Alembic migrations 0001–0032, main tables, backup schedule |
| [providers.md](providers.md) | Adding providers and models, keys, model test, model lists and fallbacks, shared task lists, budgets, current providers |
| [employees.md](employees.md) | Each team member, their tools and workspaces, model lists and `/model`, delegation, approvals and QA |
| [permissions.md](permissions.md) | Levels L0–L3, approvals and the exact-post fingerprint, per-call levels, workspace isolation, ON/OFF, escalation |
| [browser.md](browser.md) | Browser control, music and video, the file finder, and what is refused |
| [workspaces.md](workspaces.md) | `ghumr`, `bazaar`, `railzy`, `etu`, `personal`: what each holds and the isolation rules |
| [setup/](setup/README.md) | **Start here:** setting it up on macOS, Windows or Linux, and where OS-specific code goes |
| [several-computers.md](several-computers.md) | Running it on more than one computer: the main computer, standby, taking over; pairing them and asking one for something on another; each keeps its own database |
| [people-and-voices.md](people-and-voices.md) | Recognising people who enrolled themselves: consent, storage, deletion, limits, model licences |
| [deployment.md](deployment.md) | Windows startup, `run.py` commands, restart procedure, ports, dependencies |
| [backup-and-recovery.md](backup-and-recovery.md) | Daily backups, manual backup before migrations, restoring safely, the restore drill |
| [testing.md](testing.md) | pytest, ruff, mypy, frontend tsc and vitest, the eval harness and recorded results |
| [troubleshooting.md](troubleshooting.md) | What to do when the voice, team, computer commands or several computers do not work |
| [known-issues.md](known-issues.md) | Open items, deferred work, and what is blocked on the owner |

## Older documents in this folder

- [desktop-app.md](desktop-app.md): the voice inside the service and the desktop app window, in detail.
- [MORNING-SETUP.md](MORNING-SETUP.md): an earlier key setup checklist (2026-11-29). Parts are out of date:
  NVIDIA, not Anthropic, is the working model provider today (see [providers.md](providers.md)).
- [TELEGRAM_WEBHOOK.md](TELEGRAM_WEBHOOK.md): a webhook example in `examples/`. The running service uses
  long polling, not a webhook.

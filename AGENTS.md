# For AI coding agents and new developers

A personal agent OS: one Python service with a web interface, an app window, voice and Telegram. It
runs on **Windows, macOS and Linux with the same features**.

## Set it up

| System | Command (from the project folder) | Guide |
|---|---|---|
| macOS | `scripts/mac/setup.sh` | [docs/setup/mac.md](docs/setup/mac.md) |
| Windows | `powershell -ExecutionPolicy Bypass -File scripts\windows\setup.ps1` | [docs/setup/windows.md](docs/setup/windows.md) |
| Linux | `scripts/linux/setup.sh` | [docs/setup/linux.md](docs/setup/linux.md) |

Add `--autostart` (`-Autostart` on Windows) to install the app and start it at every login. Start here:
[docs/setup/README.md](docs/setup/README.md). Everything else: [docs/README.md](docs/README.md).

## Where OS-specific code goes

| Folder | Holds |
|---|---|
| `src/aos/platforms/{mac,windows,linux}/` | Everything in the program that differs per system |
| `scripts/{mac,windows,linux}/` | Setup and start scripts |
| `docs/setup/{mac,windows,linux}.md` | Setup guides |

Rules:

1. Shared code never checks `sys.platform` to choose behaviour. It asks for this computer's version:
   `from aos.platforms import part`, then `part("machine").notify(title, text)`.
2. The three folders offer the same modules and functions with the same inputs.
   `tests/unit/test_platforms.py` fails when one is missing. Add a feature to all three, or return a
   plain "not available here" result where a system cannot do it.
3. A change for one system stays in that system's folder, so the others cannot break.
4. `startup.py`, `posix.py` and `platforms/__init__.py` use the standard library only: `run.py` loads
   them before any dependency is installed.

## Before you finish

```
python -m pytest -q
python -m ruff check .
python -m mypy --platform win32     # and darwin, linux: checks the other systems' code from yours
```

(Use the project's Python: `.venv/bin/python`, or `.venv\Scripts\python.exe` on Windows.) Known failures
and how to compare: [docs/setup/README.md](docs/setup/README.md#tests).

## Do not

- Commit or print secrets. Keys live in the system's own key store under the service name `aos`; only
  their names appear in the repo ([docs/SECRETS-INDEX.md](docs/SECRETS-INDEX.md)). `.env`, `config.toml`,
  `data/` and `logs/` are git-ignored.
- Write the assistant's display name in source. It is configuration (`AOS_AGENT_NAME` in `.env`), and
  `tests/unit/test_naming_rule.py` checks it.
- Run the live service on two computers at once: they would share one Telegram account and stop each
  other's messages.

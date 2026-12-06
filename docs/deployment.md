# Deployment

The system runs on the owner's Windows PC as one Python service, started hidden at login. `run.py` is the
only supported way to set it up and start it. It uses only the standard library, so it works before any
dependency is installed, and it is safe to run again: it does only what is missing.

## Requirements

- Windows 10 or 11 (startup and desktop control are Windows-first; the app window and voice also have Linux
  and macOS paths, see [desktop-app.md](desktop-app.md)).
- Python 3.12 or newer. `uv` is used for installs when present, plain `pip` otherwise.
- Node.js and npm, to build the interface. Without Node the last build in `frontend/dist` is served.
- A microphone and speaker for the voice (optional).

## First install

```
python run.py --setup-only
```

This creates `.venv`, installs the project with its dev tools (`pip install -e ".[dev]"`, again whenever
`pyproject.toml` changes), builds the interface when its sources changed (into a staging folder, swapped in
only on success), copies `config.example.toml` to `config.toml` if missing, creates `data/<env>/` and
`logs/<env>/`, and runs `alembic upgrade head`. Then:

1. Create `.env` from `.env.example` and set `AOS_AGENT_NAME` (the assistant's display name) and
   `AOS_OWNER_NAME`.
2. In `config.toml` set `environment = "live"` for real use (dev uses a throwaway database and stub channels
   that cannot message anyone), `[telegram] chat_id`, and review the rest. `run.py` reports settings that a
   newer `config.example.toml` added and your file lacks.
3. Store keys (see [providers.md](providers.md#key-storage)):
   `python run.py --set-secret telegram_token`, `nvidia_api_key`, `elevenlabs_api_key`, `gemini_api_key`,
   `groq_api_key`. Model provider keys can also be pasted on the AI Control Center.
4. Optional parts: see [Dependencies](#dependencies-to-install).
5. `python run.py --install-autostart`, then `python run.py app --install`.

`python run.py --check` reports what is ready: Python version, venv, dependencies, `config.toml`, data
folder, schema.

## `run.py` commands

| Command | What it does |
|---|---|
| `python run.py` | Set up if needed, then start the service in the configured environment |
| `python run.py --env live` | Run against the live environment (`--env dev` for dev). Overrides `AOS_ENVIRONMENT` and `config.toml` |
| `python run.py --setup-only` | Prepare everything, do not start |
| `python run.py --check` | Report readiness and exit (no setup, no migration) |
| `python run.py --show-config` | Print the effective settings (name, environment, timezone, server, Telegram) |
| `python run.py --set-secret NAME` / `--forget-secret NAME` | Store or remove a keyring entry (input hidden) |
| `python run.py --backup` | Take a backup now and prune expired ones |
| `python run.py --restore-drill` | Restore the latest backup into a scratch copy and verify it |
| `python run.py eval ...` | Run the quality cases, bench models or compare runs (see [testing.md](testing.md)) |
| `python run.py telegram-login` | Sign the assistant's own Telegram account in, once, for calls and account messages |
| `python run.py app` | Open the interface in its own window (`app --install` / `app --uninstall` for shortcuts and open-at-login) |
| `python run.py --install-autostart` | Start the service hidden at every login, restarting it if it dies |
| `python run.py --remove-autostart` | Undo that |
| `python run.py --register-startup` | Print a Task Scheduler command for starting at boot (alternative; not the current setup) |

Every command except `app`, `--check`, `--register-startup`, `--install-autostart` and
`--remove-autostart` runs setup first, **including pending database migrations**. Back up before running
any of them after new migration files arrive (see [backup-and-recovery.md](backup-and-recovery.md)).

To send one message through the intake from a terminal (the same path as Telegram), call the CLI module
directly; `run.py` does not route `say`:

```
$env:AOS_ENVIRONMENT = "live"; .venv\Scripts\python.exe -m aos.entrypoints.cli say "status"
```

## Windows startup

**The service.** `python run.py --install-autostart` writes
`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\PersonalAgentOS.vbs`. At every login it runs, hidden:

```
Do
  run  "<repo>\.venv\Scripts\python.exe" "<repo>\run.py" --env live   (wait for it to exit)
  wait 30 seconds
Loop
```

So the service restarts about 30 seconds after it exits or crashes. It runs inside the owner's desktop
session, which screenshots, desktop control, notifications and the microphone need. No administrator
rights or stored password are needed. A second copy cannot pile up: the single-instance lock
(`data/live/instance.lock`) makes it exit at once (exit code 2). Scheduled items only fire while the PC is
on and the owner is logged in; after a gap the service reports what it missed.

**The desktop app.** `python run.py app --install` adds shortcuts named after the assistant in the Startup
folder, on the Desktop and in the Start menu, so the window opens at login. It also removes the old
browser-window opener and the old separate voice app shortcuts. It refuses to install when pywebview is
missing. The window is a separate light process: closing it leaves the service running.

## Restart procedure

A restart is needed after code or `config.toml` changes (model lists, providers, keys and budgets apply
without one).

1. If new migration files arrived, take the manual backup first
   ([backup-and-recovery.md](backup-and-recovery.md#manual-backup-before-a-migration)).
2. Stop the running service process. The startup loop starts it again within about 30 seconds:

   ```powershell
   Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
     Where-Object { $_.CommandLine -like '*run.py*--env live*' } |
     ForEach-Object { Stop-Process -Id $_.ProcessId }
   ```

   This is a hard stop, so the next start may say it is back after a crash. Running jobs are recovered:
   queued jobs go back in the queue and interrupted ones are retried once as linked attempts.
3. Wait for it to come back: the interface at http://127.0.0.1:8420 answers, `GET /api/health` reports ok,
   and Telegram gets the start notice. The start runs setup first (dependency install if `pyproject.toml`
   changed, interface build if its sources changed, migrations), so it can take a few minutes; one start on
   2026-12-05 took about 4 minutes.

**To stop it completely** (for example to restore a backup), stop the loop first, then the service:

```powershell
Get-CimInstance Win32_Process -Filter "Name='wscript.exe'" |
  Where-Object { $_.CommandLine -like '*PersonalAgentOS.vbs*' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId }
# then the python command from step 2
```

Start it again with `wscript "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\PersonalAgentOS.vbs"`,
or sign out and in.

In a console (`python run.py --env live` in a terminal), Ctrl-C, closing the window, logoff and shutdown all
stop cleanly.

## Ports and network

| Port | Use |
|---|---|
| 8420 (`127.0.0.1` only) | The service: interface, JSON API, event stream. Set by `[server] host` and `port`. The app window and the voice's own tools call it too (`[voice_app] api_base`). If the port is taken, the service keeps running without the interface and says so. |
| Vite default (5173) | Only when running `npm run dev` in `frontend/` for interface development; it proxies `/api`, `/static`, `/media` to 8420. |

No inbound ports are opened. Telegram uses long polling (outbound). Model providers, ElevenLabs, NVIDIA,
Gemini and Groq are outbound HTTPS. The webhook example on port 8080 in `examples/` is not part of the
service.

## Dependencies to install

`run.py` installs everything in `pyproject.toml`, including a bundled ffmpeg binary (`imageio-ffmpeg`) used
for video and audio. These extra parts are installed by hand into the venv:

| Part | Needed for | Install | On this PC (2026-12-06) |
|---|---|---|---|
| FFmpeg with **ffprobe** on PATH | Telegram calls (py-tgcalls needs ffprobe; the bundled binary has no ffprobe) | Install FFmpeg system-wide, for example `winget install Gyan.FFmpeg`. The caller also looks in the WinGet packages folder, `C:\ffmpeg\bin` and `C:\Program Files\ffmpeg\bin` | Gyan.FFmpeg 9.1 (winget), on PATH |
| `kurigram` and `py-tgcalls` | The assistant's own Telegram account: calls and account messages | `.venv\Scripts\python.exe -m pip install kurigram py-tgcalls` (kurigram is the maintained pyrogram; py-tgcalls 3.x does not work with old pyrogram 2.0.x). Then `python run.py telegram-login` and `[telegram_caller] enabled = true`, `call_target` | Kurigram 2.2.28, py-tgcalls 3.0.1 |
| `pywebview` | The desktop app window | `.venv\Scripts\python.exe -m pip install -e ".[app]"` (uses Edge WebView2, already in Windows 10/11) | 6.2.1 |
| `pywinauto` (optional) | `desktop.click`, `desktop.read` and the read-back of `desktop.type` | `.venv\Scripts\python.exe -m pip install pywinauto` | Not installed |

The service starts without any of them: each is imported only when used, and a missing one is reported where
it is needed.

## Logs

`logs/<env>/`: one structured JSON file per day (kept `[logging] keep_days`, default 30) plus readable console
output. Startup problems are printed, not only logged: an invalid configuration exits with code 3, a held
lock with code 2.

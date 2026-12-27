# Deployment

For a first setup on any system, follow [setup/](setup/README.md). This document has the details, mostly for
Windows.

The system runs on the owner's Windows PC as one Python service, started hidden at login. `run.py` is the
only supported way to set it up and start it. It uses only the standard library, so it works before any
dependency is installed, and it is safe to run again: it does only what is missing.

## Requirements

- Windows 10 or 11, macOS or Linux (see [setup/](setup/README.md) for what differs).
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

1. Create `.env` from `.env.example` and set `AOS_OWNER_NAME`. The assistant's name follows
   the system (`assistant-names.toml`); `ASSISTANT_NAME` in `.env` gives this computer another one. The name
   starts every Telegram message it sends, so two computers can be told apart.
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
`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\PersonalAgentOS.vbs` (the text comes from
`src/aos/platforms/windows/startup.py`; run the command again after an update to rewrite it). At every login it runs, hidden:

```
flag = <repo>\data\live\state\quit-requested
if flag exists:  older than this boot -> delete it;  else -> stop here (he quit in this session)
Do
  run  "<repo>\.venv\Scripts\python.exe" "<repo>\run.py" --env live   (wait for it to exit)
  if flag exists or the exit code was 2 -> stop looping
  wait 30 seconds
  if flag exists -> stop looping
Loop
```

So the service restarts about 30 seconds after it exits or crashes, unless it was quit. It runs inside the
owner's desktop session, which screenshots, desktop control, notifications and the microphone need. No
administrator rights or stored password are needed. A second copy cannot pile up: the single-instance lock
(`data/live/instance.lock`) makes it exit at once with code 2, and a loop whose run ends with code 2 stops,
because the copy that holds the lock has its own loop. Scheduled items only fire while the PC is on and the
owner is logged in; after a gap the service reports what it missed.

**The desktop app.** `python run.py app --install` adds shortcuts named after the assistant in the Startup
folder, on the Desktop and in the Start menu, so the window opens at login. It also removes the old
browser-window opener and the old separate voice app shortcuts. It refuses to install when pywebview is
missing. The window is a separate light process: closing it leaves the service running.

## Quit and start again

**Quit.** **System** chip in the top bar > **Shut down <name> completely** (or the owner
menu, top right > **Shut down <name>**), then confirm "Stop <name> completely?
Voice, team work, Telegram and reminders stop until you open <name> again." By voice: "shut down", "quit"
or "band karo completely"; the voice asks once "Shut down everything, sir?" and quits only after a yes in
the next turn ("Shutting down, sir."). Not on a Telegram call, and not from Telegram at all (see
[known-issues.md](known-issues.md)).

Both call `POST /api/system/quit` with `{"confirm": true}` (loopback and same-origin only, like every
change). The service then:

1. writes `data/live/state/quit-requested` (time and source), logs a `system.quit_requested` event, and
   answers 200;
2. 1.5 s later stops the way Ctrl-C does: the voice engine and mic close, the scheduler loop stops, the
   "stopped" notice goes out, Telegram polling stops, the team shuts down, the lock is released and the
   process exits (forced after 60 s if a thread hangs);
3. the startup loop sees the flag when the run ends and stops instead of restarting.

The app window closes too: the page calls `window.pywebview.api.quit()`, and a window that sees the flag
appear (a voice quit) closes itself.

**Start again.** Open the app: the desktop icon, the Start-menu entry, or the next login (the app's Startup
shortcut). The app deletes the flag first. If the service does not answer and no startup loop or service
process is running, it starts the installed `PersonalAgentOS.vbs` under `wscript` (hidden `run.py --env
live` plus the restart loop, exactly as at login; without that script it starts `run.py --env <env>` alone,
hidden). It does this at once after a quit, and otherwise every 20 seconds while the window still shows
"Starting…", so at login it does not race the Startup script. The window then opens as usual: "Starting…"
until the service answers (setup can take minutes after an update). A quit means "off until the next login or
an app launch": at login the Startup script deletes a flag older than the current boot. With Windows Fast
Startup a shutdown is not a full boot, so the script may keep a flag from before the shutdown; the app's own
Startup shortcut clears it and starts the service within about 20 seconds.

A service started any other way (for example `python run.py --env live` in a terminal) deletes a leftover
flag when it starts.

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
or sign out and in, or open the app. Quit (above) does the same stop cleanly, without killing processes.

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

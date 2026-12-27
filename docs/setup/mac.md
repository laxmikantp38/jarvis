# Setup on macOS

## Needs

- Python 3.12 or newer from [python.org](https://www.python.org/downloads/).
- Apple's command line tools (`xcode-select --install`), for the microphone at login.
- Node.js, only to rebuild the interface; without it the last build is used.
- About 5 GB free on a Mac that needs the small Linux system for calls (see below).

## Install

```
scripts/mac/setup.sh                 # prepare everything
scripts/mac/setup.sh --autostart     # the same, plus the app and start at login
```

Then follow steps 3 to 7 in [the overview](README.md).

## Start and stop

| To | Do |
|---|---|
| Open the app window | Open it from the Desktop, `~/Applications` or Spotlight, or `scripts/mac/start.sh app` |
| Run in a terminal | `scripts/mac/start.sh` (Ctrl-C stops it) |
| Start at every login | `.venv/bin/python run.py --install-autostart` and `.venv/bin/python run.py app --install` |
| Stop starting at login | `.venv/bin/python run.py --remove-autostart` and `.venv/bin/python run.py app --uninstall` |
| Switch it off completely | Owner menu > **Quit** in the app. It stays off until the app is opened or the Mac restarts |
| Restart after a code change | `kill -INT $(lsof -tnP -iTCP:8420 -sTCP:LISTEN)`; with autostart it is back in about 30 s |

Closing the window leaves the service, voice and Telegram running.

## What start at login writes

- `~/Library/LaunchAgents/local.aos.service.plist`: runs the service.
- `~/.aos/Service.app`: a small app the LaunchAgent starts, built from `platforms/mac/service_app.m`. macOS gives
  the microphone to an app, and Python from python.org may not ask for it, so a service started without this
  app hears only silence. It is not rebuilt unless it changes, because the permission belongs to that build.
- `~/.aos/aos-keeper.sh`: the script that app runs. It starts the service again 30 s after it ends, and stops for a
  Quit or when another copy is running (exit code 2). It holds the project's full path, so install again after
  moving the folder.
- `~/Library/LaunchAgents/local.aos.<name>.plist` and `<name>.app`: the app window.

The log is `logs/autostart.log`; the service's own logs are in `logs/live/`.

## Chiku bridge at login

`scripts/mac/chiku-autostart.sh` in Terminal. It asks for the bridge token once (hidden), keeps it in the Keychain,
and starts the bridge at every login and again if it stops. `--new-token` replaces the token, `--remove` undoes
it. The bridge kit is expected next to this project; set `BRIDGE_DIR` if it is elsewhere. Log:
`logs/chiku-bridge.log`.

## Permissions macOS asks for

System Settings > Privacy & Security. They are asked in the assistant's name when it starts at login, and in
the terminal's or editor's name when it was started there:

- **Microphone:** voice.
- **Camera:** so the personal assistant can see you in a talk. The camera icon in the app turns it off.
- **Accessibility:** typing into other apps.
- **Screen Recording:** screenshots.
- **Automation:** controlling other apps, restart and shut down.

## Telegram calls

- **Apple Silicon, macOS 14 or newer:** the call library is installed directly. It also needs FFmpeg
  (`brew install ffmpeg`).
- **Intel, or older macOS:** the library has no build for them, but it has one for Linux. Setup installs
  [Lima](https://lima-vm.io) in `~/.local` and a small Linux system called `calls`, with no access to the
  Mac's files. `platforms/mac/calls.py` gives the shared caller stand-ins for the library and starts
  `calls_guest.py` inside Linux for each call. The Telegram login is passed for that call only and is not
  stored there. If Linux is stopped, for example after a restart, the first call starts it, which takes up to
  a minute.

Check it:

```
~/.local/bin/limactl list
~/.local/bin/limactl shell --workdir /tmp calls bash -c '~/calls/bin/python -c "import pyrogram, pytgcalls; print(1)"'
```

Remove it with `~/.local/bin/limactl delete -f calls`. Calls then arrive as voice notes.

## Problems

| Sign | Cause and fix |
|---|---|
| `CERTIFICATE_VERIFY_FAILED` | Python from python.org has no certificates. The service uses the ones from `certifi` (`machine.prepare`); your own scripts need `SSL_CERT_FILE=$(.venv/bin/python -m certifi)` |
| Telegram log says `Conflict: terminated by other getUpdates request` | Another computer is running it. Current copies sort this out themselves ([several computers](../several-computers.md)); stop an older copy |
| Voice hears nothing | `logs/autostart.log` says `microphone: allowed` or `not allowed` at each start. If not allowed, switch it on in System Settings > Privacy & Security > Microphone, then restart. If that line is missing, run `xcode-select --install`, then `run.py --install-autostart` |
| `calling needs kurigram ...` | Run `scripts/mac/setup.sh` again |

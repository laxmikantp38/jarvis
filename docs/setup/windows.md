# Setup on Windows

## Needs

- Windows 10 or 11, and Python 3.12 or newer from [python.org](https://www.python.org/downloads/) (not the
  Microsoft Store one).
- Node.js, only to rebuild the interface; without it the last build is used.
- FFmpeg with `ffprobe`, for Telegram calls: `winget install Gyan.FFmpeg`.

## Install

```
powershell -ExecutionPolicy Bypass -File scripts\windows\setup.ps1              # prepare everything
powershell -ExecutionPolicy Bypass -File scripts\windows\setup.ps1 -Autostart   # plus the app and start at login
```

Then follow steps 3 to 7 in [the overview](README.md).

## Start and stop

| To | Do |
|---|---|
| Open the app window | The Desktop or Start-menu icon, or `scripts\windows\start.ps1 app` |
| Run in a terminal | `scripts\windows\start.ps1` (Ctrl-C stops it) |
| Start at every login | `.venv\Scripts\python.exe run.py --install-autostart` and `... run.py app --install` |
| Stop starting at login | `... run.py --remove-autostart` and `... run.py app --uninstall` |
| Switch it off completely | Owner menu > **Quit** in the app |

What the login script does, step by step, and how to restart the service:
[deployment.md](../deployment.md#windows-startup).

## Optional

- `.venv\Scripts\python.exe -m pip install pywinauto`: clicking and reading inside other apps.
- `scripts\windows\chiku-autostart.ps1`: starts the Chiku bridge and Tailscale at login.

## Updating a computer that already runs it

Pull, then restart. The login script and shortcuts already installed keep working: they start `run.py` and
`aos.desktop`, which have not moved.

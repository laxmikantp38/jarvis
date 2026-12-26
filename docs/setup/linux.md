# Setup on Linux

Written for Ubuntu and Debian; use your own package manager elsewhere. **This path has automated tests but
has not yet been run on a real Linux desktop.**

## Needs

- Python 3.12 or newer with `python3-venv`.
- Node.js, only to rebuild the interface; without it the last build is used.
- A desktop session with a key store (GNOME Keyring or KWallet).

## Install

```
scripts/linux/setup.sh                 # prepare everything
scripts/linux/setup.sh --autostart     # the same, plus the app and start at login
```

The script lists any system packages that are missing. All of them together:

```
sudo apt install ffmpeg libportaudio2 libnotify-bin wmctrl xdotool xclip wl-clipboard xprintidle
```

Then follow steps 3 to 7 in [the overview](README.md).

## Start and stop

| To | Do |
|---|---|
| Open the app window | The desktop or applications-menu entry, or `scripts/linux/start.sh app` |
| Run in a terminal | `scripts/linux/start.sh` (Ctrl-C stops it) |
| Start at every login | `.venv/bin/python run.py --install-autostart` and `.venv/bin/python run.py app --install` |
| Stop starting at login | `.venv/bin/python run.py --remove-autostart` and `.venv/bin/python run.py app --uninstall` |

Start at login writes `~/.config/autostart/aos-service.desktop` and `~/.local/share/aos/aos-keeper.sh`, which
starts the service again 30 s after it ends.

## Limits

- Window control needs X11; Wayland blocks most of it.
- The app window needs GTK or Qt: `.venv/bin/python -m pip install 'pywebview[qt]'`.

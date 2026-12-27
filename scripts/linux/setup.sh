#!/bin/bash
# Sets the assistant up on Linux. Safe to run again: it only does what is missing.
#
#   scripts/linux/setup.sh               prepare everything
#   scripts/linux/setup.sh --autostart   also add the app, and start both at every login
set -euo pipefail
cd "$(dirname "$0")/../.."
say() { printf '  %s\n' "$*"; }

python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null ||
  { say "Python 3.12 or newer is needed (with python3-venv)."; exit 1; }

python3 run.py --setup-only
PY=.venv/bin/python
say "the app window, the Telegram account and calls ..."
"$PY" -m pip install --quiet --prefer-binary -e ".[app]" kurigram py-tgcalls

missing=""
command -v ffprobe >/dev/null || missing="$missing ffmpeg"
command -v wmctrl >/dev/null || missing="$missing wmctrl"
command -v xdotool >/dev/null || missing="$missing xdotool"
command -v notify-send >/dev/null || missing="$missing libnotify-bin"
command -v xclip >/dev/null || command -v wl-copy >/dev/null || missing="$missing xclip wl-clipboard"
command -v xprintidle >/dev/null || missing="$missing xprintidle"
ldconfig -p 2>/dev/null | grep -q libportaudio || missing="$missing libportaudio2"
"$PY" -c 'import gi' 2>/dev/null || "$PY" -c 'import qtpy' 2>/dev/null ||
  say "the app window also needs GTK or Qt: $PY -m pip install 'pywebview[qt]'"
[ -z "$missing" ] || say "for every feature, also run: sudo apt install$missing"

if [ "${1:-}" = --autostart ]; then
  "$PY" run.py --install-autostart
  "$PY" run.py app --install
fi
say "ready. Start it with: scripts/linux/start.sh"

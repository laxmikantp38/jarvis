#!/bin/bash
# Sets the assistant up on a Mac. Safe to run again: it only does what is missing.
#
#   scripts/mac/setup.sh               prepare everything
#   scripts/mac/setup.sh --autostart   also add the app, and start both at every login
set -euo pipefail
cd "$(dirname "$0")/../.."

LIMA_VERSION=2.3.2
say() { printf '  %s\n' "$*"; }

PYTHON=""
for candidate in python3.14 python3.13 python3.12 python3; do
  if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
    PYTHON=$candidate; break
  fi
done
[ -n "$PYTHON" ] || { say "Python 3.12 or newer is needed: https://www.python.org/downloads/"; exit 1; }

"$PYTHON" run.py --setup-only
PY=.venv/bin/python

say "the app window and the Telegram account ..."
"$PY" -m pip install --quiet --prefer-binary -e ".[app]" kurigram

macos=$(sw_vers -productVersion | cut -d. -f1)
if [ "$(uname -m)" = arm64 ] && [ "$macos" -ge 14 ]; then
  "$PY" -m pip install --quiet --prefer-binary py-tgcalls
  command -v ffprobe >/dev/null || say "calls also need FFmpeg: brew install ffmpeg"
else
  # No build of the call library for this Mac: a small Linux system places the calls.
  LIMACTL=$(command -v limactl || echo "$HOME/.local/bin/limactl")
  if [ ! -x "$LIMACTL" ]; then
    say "Lima (a small Linux system, for Telegram calls) ..."
    arch=$(uname -m); file="lima-$LIMA_VERSION-Darwin-$arch.tar.gz"
    from="https://github.com/lima-vm/lima/releases/download/v$LIMA_VERSION"
    work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
    curl -fsSL "$from/$file" -o "$work/$file"
    curl -fsSL "$from/SHA256SUMS" -o "$work/SHA256SUMS"
    (cd "$work" && grep " \*\{0,1\}$file\$" SHA256SUMS | shasum -a 256 -c - >/dev/null)
    mkdir -p "$HOME/.local" && tar xzf "$work/$file" -C "$HOME/.local"
  fi
  if ! "$LIMACTL" list --quiet | grep -qx calls; then
    say "creating the Linux system (a download, a few minutes) ..."
    "$LIMACTL" start --name=calls --mount-none --tty=false
  elif [ "$("$LIMACTL" list calls --format '{{.Status}}')" != Running ]; then
    "$LIMACTL" start --tty=false calls
  fi
  in_linux() { "$LIMACTL" shell --workdir /tmp calls bash -c "$1" </dev/null; }
  if ! in_linux '~/calls/bin/python -c "import pyrogram, pytgcalls" 2>/dev/null && command -v ffprobe >/dev/null'; then
    say "the call library inside it ..."
    in_linux 'sudo apt-get update -qq && sudo apt-get install -y -qq python3-venv ffmpeg >/dev/null && python3 -m venv ~/calls && ~/calls/bin/pip install --quiet kurigram py-tgcalls'
  fi
fi

if [ "${1:-}" = --autostart ]; then
  "$PY" run.py --install-autostart
  "$PY" run.py app --install
fi
say "ready. Start it with: scripts/mac/start.sh"

#!/bin/bash
# Starts the Chiku bridge at every login, and again if it stops.
#   scripts/mac/chiku-autostart.sh              install (asks for the token once, input hidden)
#   scripts/mac/chiku-autostart.sh --new-token  replace the token, then restart the bridge
#   scripts/mac/chiku-autostart.sh --remove     stop starting it (the token stays in the Keychain)
# BRIDGE_DIR=/path when the bridge kit is not next to this project.
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT=$PWD
PY="$ROOT/.venv/bin/python"
BRIDGE="${BRIDGE_DIR:-$(dirname "$ROOT")/jarvis-bridge-kit}/chiku_bridge.py"
LABEL=local.aos.chiku-bridge
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"
LOG="$ROOT/logs/chiku-bridge.log"

unload() {
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  for _ in $(seq 20); do launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1 || return 0; sleep 0.5; done
}

if [ "${1:-}" = "--remove" ]; then
  unload
  rm -f "$PLIST"
  echo "The bridge no longer starts at login."
  exit 0
fi

[ -x "$PY" ] || { echo "Run scripts/mac/setup.sh first."; exit 1; }
[ -f "$BRIDGE" ] || { echo "Bridge not found: $BRIDGE (set BRIDGE_DIR)"; exit 1; }

has_token() { "$PY" -c 'import keyring, sys; sys.exit(not keyring.get_password("aos", "chiku_bridge_token"))'; }
if [ "${1:-}" = "--new-token" ] || ! has_token; then
  [ -t 0 ] || { echo "Run this in Terminal: it asks for the bridge token."; exit 1; }
  echo "Type the bridge token: the same one Chiku has. Nothing shows while you type."
  "$PY" -m aos.entrypoints.cli set-secret chiku_bridge_token
  has_token || { echo "No token was saved; nothing installed."; exit 1; }
fi

mkdir -p "$HOME/Library/LaunchAgents" "$ROOT/logs"
"$PY" - "$PLIST" "$LABEL" "$PY" "$ROOT/scripts/mac/chiku_bridge_start.py" "$BRIDGE" "$LOG" <<'PYTHON'
import plistlib
import sys

path, label, python, start, bridge, log = sys.argv[1:]
with open(path, "wb") as out:
    plistlib.dump(
        {
            "Label": label,
            "ProgramArguments": [python, start, bridge],
            "RunAtLoad": True,
            "KeepAlive": {"SuccessfulExit": False},
            "ThrottleInterval": 30,
            "StandardOutPath": log,
            "StandardErrorPath": log,
        },
        out,
    )
PYTHON
unload
launchctl bootstrap "$DOMAIN" "$PLIST"

# Tailscale keeps this setting across restarts. Serve is private; never use Funnel here.
TAILSCALE=$(command -v tailscale || echo /Applications/Tailscale.app/Contents/MacOS/Tailscale)
if [ ! -x "$TAILSCALE" ]; then
  echo "Tailscale is not installed: Chiku cannot reach the bridge until it is."
elif ! "$TAILSCALE" serve status 2>/dev/null | grep -q '127.0.0.1:8765'; then
  "$TAILSCALE" serve --bg 8765
fi

sleep 3
if curl -sf -m 3 http://127.0.0.1:8765/health >/dev/null; then echo "The bridge is running."; else echo "The bridge is not answering yet; see $LOG"; fi
if tail -1 "$LOG" 2>/dev/null | grep -q 'another copy'; then
  echo "A copy started by hand is still running. Stop it (Ctrl-C in its window) and this one takes over within 10 seconds."
fi
echo "It now starts at every login."

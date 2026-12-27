"""Starts the Chiku bridge with its token from the Mac's Keychain (service `aos`).

Run by the login item that `chiku-autostart.sh` installs. The token is handed to the bridge in
its environment only; it is never printed or written to a file.
"""

# ruff: noqa: T201 - its output is the login item's log
from __future__ import annotations

import os
import socket
import sys
import time
from pathlib import Path

import keyring

SERVICE = "aos"
NAME = "chiku_bridge_token"
PORT = int(os.environ.get("CHIKU_BRIDGE_PORT", "8765"))
WAIT_S = 10


def taken() -> bool:
    with socket.socket() as probe:
        probe.settimeout(2)
        return probe.connect_ex(("127.0.0.1", PORT)) == 0


def main() -> int:
    bridge = Path(sys.argv[1])
    token = keyring.get_password(SERVICE, NAME)
    if not token:
        print("no bridge token in the Keychain: run scripts/mac/chiku-autostart.sh", flush=True)
        return 0  # not restarted until the token is there
    if taken():
        print(f"port {PORT} is in use by another copy; taking over when it stops", flush=True)
        while taken():
            time.sleep(WAIT_S)
    os.chdir(bridge.parent)
    os.execve(  # noqa: S606 - fixed arguments, no shell
        sys.executable,
        [sys.executable, "-u", str(bridge)],
        {**os.environ, "CHIKU_BRIDGE_TOKEN": token},
    )


if __name__ == "__main__":
    raise SystemExit(main())

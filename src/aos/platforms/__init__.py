"""What differs per operating system, one folder each: `windows`, `mac` and `linux`.

Every folder has the same modules with the same names, so the rest of the code asks for "this
computer's" version and never checks the system itself:

- `machine`: scripts, power, notifications, clipboard, opening things, sounds, idle time, fonts
- `desktop`: finding, opening and controlling application windows
- `startup`: starting the service at login and keeping it running
- `app_install`: the desktop app's icon, menu entry and open-at-login
- `window`: the app window's native touches (icon, zoom)
- `calls`: which library places Telegram calls
- `lock`: one copy of the app at a time
- `shutdown`: hearing that the computer is shutting down
- `capabilities`: what works on this computer (detection only)

`startup` uses the standard library only: `run.py` needs it before any dependency is installed.
"""

from __future__ import annotations

import sys
from importlib import import_module
from typing import Any

WINDOWS, MAC, LINUX = "windows", "mac", "linux"


def os_name(system: str = sys.platform) -> str:
    """The folder for `system`, a `sys.platform` value ("win32", "darwin", "linux")."""
    return {"win32": WINDOWS, "darwin": MAC}.get(system, LINUX)


def part(name: str, system: str = sys.platform) -> Any:
    """This computer's version of a module, loaded only when it is asked for."""
    return import_module(f"{__name__}.{os_name(system)}.{name}")

"""Starting the service at login on Linux, and keeping it running.

`python run.py --install-autostart` writes an autostart entry and the small script it runs. The
script starts the service, starts it again 30 s after it ends, and stops for a quit or when
another copy is running: the same rules as on Windows. Standard library only: `run.py` uses it
before any dependency exists.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from aos.platforms import posix

SCRIPT = "aos-keeper.sh"
BOOT = "sed -n 's/^btime //p' /proc/stat"
MODIFIED = "stat -c %Y"


def entry_file() -> Path:
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return config / "autostart" / "aos-service.desktop"


def script_file() -> Path:
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return data / "aos" / SCRIPT


def installed() -> Path | None:
    return script_file() if entry_file().is_file() and script_file().is_file() else None


def entry() -> str:
    return "\n".join(
        [
            "[Desktop Entry]",
            "Type=Application",
            "Name=Assistant service",
            "Comment=Keeps the assistant running",
            f'Exec=/bin/sh "{script_file()}"',
            "Terminal=false",
            "X-GNOME-Autostart-enabled=true",
            "",
        ]
    )


def install(python: Path, root: Path) -> Path:
    del python  # the script runs the project's own
    posix.write_keeper(script_file(), posix.keeper_script(root, "live", BOOT, MODIFIED))
    entry_file().parent.mkdir(parents=True, exist_ok=True)
    entry_file().write_text(entry(), encoding="utf-8")
    return entry_file()


def remove() -> bool:
    found = entry_file().is_file()
    entry_file().unlink(missing_ok=True)
    script_file().unlink(missing_ok=True)
    return found


def command(launcher: Path) -> list[str]:
    """Runs the installed keeper now, as login does."""
    return ["/bin/sh", str(launcher)]


def spawn_options() -> dict[str, Any]:
    return {"start_new_session": True}


def local_paths(text: str, root: Path, home: Path) -> str:
    return posix.local_paths(text, root, home)


def boot_help(python: Path, root: Path, task: str) -> list[str]:
    del python, root, task
    return [
        "On Linux it starts when you log in, not before: the microphone, the screen and",
        "your saved keys belong to your login. Run: python run.py --install-autostart",
    ]

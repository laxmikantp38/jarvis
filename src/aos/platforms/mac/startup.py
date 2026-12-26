"""Starting the service at login on a Mac, and keeping it running.

`python run.py --install-autostart` writes a LaunchAgent and the small script it runs. The script
starts the service, starts it again 30 s after it ends, and stops for a quit or when another copy
is running: the same rules as on Windows. Standard library only: `run.py` uses it before any
dependency exists.
"""

from __future__ import annotations

import plistlib
from pathlib import Path
from typing import Any

from aos.platforms import posix

LABEL = "local.aos.service"
SCRIPT = "aos-keeper.sh"
BOOT = "sysctl -n kern.boottime | sed 's/^{ sec = \\([0-9]*\\).*/\\1/'"
MODIFIED = "/usr/bin/stat -f %m"
SEARCH = ("/usr/local/bin", "/opt/homebrew/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin")
"""A login start gets almost no PATH; these are where git, node and ffmpeg usually are."""


def agent_file() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def script_file() -> Path:
    return Path.home() / ".aos" / SCRIPT


def installed() -> Path | None:
    return script_file() if agent_file().is_file() and script_file().is_file() else None


def agent(root: Path, home: Path) -> bytes:
    log = str(root / "logs" / "autostart.log")
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": ["/bin/sh", str(script_file())],
            "WorkingDirectory": str(root),
            "RunAtLoad": True,
            "ProcessType": "Interactive",
            "EnvironmentVariables": {
                "PATH": ":".join([str(home / ".local" / "bin"), *SEARCH]),
                "LANG": "en_US.UTF-8",
            },
            "StandardOutPath": log,
            "StandardErrorPath": log,
        }
    )


def install(python: Path, root: Path) -> Path:
    del python  # the script runs the project's own
    (root / "logs").mkdir(exist_ok=True)
    posix.write_keeper(script_file(), posix.keeper_script(root, "live", BOOT, MODIFIED))
    agent_file().parent.mkdir(parents=True, exist_ok=True)
    agent_file().write_bytes(agent(root, Path.home()))
    return agent_file()


def remove() -> bool:
    found = agent_file().is_file()
    agent_file().unlink(missing_ok=True)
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
        "On a Mac it starts when you log in, not before: the microphone, the screen and",
        "your saved keys belong to your login. Run: python run.py --install-autostart",
    ]

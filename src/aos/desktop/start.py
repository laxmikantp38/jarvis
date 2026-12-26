"""Opening the app starts everything again: the quit flag is cleared and a stopped service started.

The service is started the way login starts it: on Windows, the installed keeper script
(`aos.desktop.keeper`) under wscript, which runs `run.py --env <env>` hidden and restarts it.
Without that script (not installed, or not Windows) `run.py` is started on its own, hidden.
Nothing is started while the service answers, or while a keeper or a service process is
already running (it may still be setting up, which takes minutes after an update).
"""

from __future__ import annotations

import contextlib
import logging
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aos.desktop.keeper import LAUNCHER

log = logging.getLogger(__name__)

UP = "up"
STARTING = "starting"
STARTED = "started"
FAILED = "failed"

Spawn = Callable[..., Any]


def clear_quit(flag: Path) -> bool:
    """Remove the quit flag; True when there was one (the owner had quit)."""
    if not flag.exists():
        return False
    with contextlib.suppress(OSError):
        flag.unlink()
    return True


def is_service(args: list[str]) -> bool:
    """A command line that is the service or its keeper (not the app, not a one-off command)."""
    line = " ".join(args).lower()
    if LAUNCHER.lower() in line:
        return True
    if "aos.entrypoints.service" in line:
        return True
    names = [Path(a).name.lower() for a in args]
    return "run.py" in names and "--env" in names and "app" not in names


def _command_lines() -> Iterable[list[str]]:
    try:
        import psutil  # type: ignore[import-untyped,unused-ignore]
    except ImportError:
        return []
    found = []
    for process in psutil.process_iter(["cmdline"]):
        with contextlib.suppress(Exception):
            found.append([str(a) for a in process.info.get("cmdline") or []])
    return found


def already_running(lines: Callable[[], Iterable[list[str]]] = _command_lines) -> bool:
    return any(is_service(args) for args in lines())


def _console_python() -> Path:
    """python.exe beside pythonw.exe: the service runs in a hidden console, as at login."""
    here = Path(sys.executable)
    console = here.with_name("python.exe")
    return console if sys.platform == "win32" and console.exists() else here


def start_service(root: Path, environment: str, launcher: Path | None, spawn: Spawn) -> str:
    """Start the keeper (or the service alone); returns STARTED or FAILED."""
    quiet: dict[str, Any] = {
        "cwd": str(root),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        quiet["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        quiet["start_new_session"] = True
    try:
        if sys.platform == "win32" and launcher is not None and launcher.is_file():
            spawn(["wscript.exe", str(launcher)], **quiet)
        else:
            spawn([str(_console_python()), str(root / "run.py"), "--env", environment], **quiet)
    except OSError:
        log.warning("could not start the service", exc_info=True)
        return FAILED
    return STARTED


@dataclass
class Starter:
    """What the window calls while the service does not answer."""

    url: str
    root: Path
    environment: str
    launcher: Path | None
    probe: Callable[[str], bool]
    running: Callable[[], bool] = already_running
    spawn: Spawn = subprocess.Popen

    def __call__(self) -> str:
        if self.probe(self.url):
            return UP
        if self.running():
            return STARTING
        log.info("the service is not running; starting it")
        return start_service(self.root, self.environment, self.launcher, self.spawn)

"""Opens everything again after a restart: `python -m aos.desktop.again <service process id>`.

A restart is a quit followed by opening the app. The service starts this small program and then
quits, which also closes the window; this waits until both are really gone and opens the app,
which starts the service again the way an icon does. It is on its own, so it outlives both.
"""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psutil  # type: ignore[import-untyped,unused-ignore]

from aos.common import paths
from aos.desktop.instance import AlreadyRunning, SingleInstance
from aos.platforms import part

SERVICE_ENDS_S = 80.0
"""Longer than the quit's own limit, after which the service is ended hard."""
WINDOW_ENDS_S = 20.0
SETTLE_S = 2.0
"""For the keeper to see the quit and end too."""


def spawn(service_pid: int, run: Callable[..., Any] = subprocess.Popen) -> None:
    """Start this program apart from the service. Raises OSError when it cannot."""
    quiet: dict[str, Any] = {
        "cwd": str(paths.project_root()),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        **part("startup").spawn_options(),
    }
    run([sys.executable, "-m", __name__, str(service_pid)], **quiet)


def until(done: Callable[[], bool], seconds: float) -> bool:
    end = time.monotonic() + seconds
    while not done():
        if time.monotonic() > end:
            return False
        time.sleep(0.5)
    return True


def window_closed(folder: Path) -> bool:
    try:
        with SingleInstance(folder):
            return True
    except AlreadyRunning:
        return False


def main(service_pid: int) -> int:
    from aos.adapters.system.settings import load_settings
    from aos.desktop.__main__ import run_app

    until(lambda: not psutil.pid_exists(service_pid), SERVICE_ENDS_S)
    until(lambda: window_closed(paths.project_root() / "data" / "desktop-app"), WINDOW_ENDS_S)
    time.sleep(SETTLE_S)
    return run_app(load_settings())


if __name__ == "__main__":
    raise SystemExit(main(int(sys.argv[1])))

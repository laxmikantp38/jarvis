"""Desktop control, one adapter per OS. Nothing here loads a heavy library until it is used."""

from __future__ import annotations

import sys

import psutil  # type: ignore[import-untyped,unused-ignore]

from aos.ports.desktop import Desktop

_OUR_MODULES = ("aos.", "-m aos", "run.py")


def desktop_for_platform(platform: str = sys.platform) -> Desktop:
    if platform == "win32":
        from aos.adapters.desktop.windows import WindowsDesktop  # noqa: PLC0415 - per OS

        return WindowsDesktop()
    if platform == "darwin":
        from aos.adapters.desktop.macos import MacDesktop  # noqa: PLC0415 - per OS

        return MacDesktop()
    from aos.adapters.desktop.linux import LinuxDesktop  # noqa: PLC0415 - per OS

    return LinuxDesktop()


def runs_this_service(pid: int) -> bool:
    """A Python process running this assistant (the service or its app window)."""
    try:
        process = psutil.Process(pid)
        if not process.name().lower().startswith("python"):
            return False
        command = " ".join(process.cmdline())
    except (psutil.Error, OSError):
        return False
    return any(mark in command for mark in _OUR_MODULES)
